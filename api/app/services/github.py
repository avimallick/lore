from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx
from psycopg import Connection

from app.config import Settings, get_settings

DISCUSSION_META_QUERY = """
query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) {
    discussion(number: $number) {
      id
      title
      body
      url
      createdAt
      closed
      author { login }
      authorAssociation
      answer { url }
      comments { totalCount }
    }
  }
}
"""

COMMENTS_PAGE_QUERY = """
query($owner: String!, $name: String!, $number: Int!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    discussion(number: $number) {
      comments(first: 50, after: $cursor) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id
          author { login }
          authorAssociation
          body
          createdAt
          url
          reactionGroups {
            content
            reactors { totalCount }
          }
          replies(first: 50) {
            pageInfo { hasNextPage endCursor }
            nodes {
              id
              author { login }
              authorAssociation
              body
              createdAt
              url
              reactionGroups {
                content
                reactors { totalCount }
              }
            }
          }
        }
      }
    }
  }
}
"""

REPLIES_QUERY = """
query($owner: String!, $name: String!, $number: Int!, $commentId: ID!, $cursor: String) {
  repository(owner: $owner, name: $name) {
    discussion(number: $number) {
      comment(id: $commentId) {
        replies(first: 50, after: $cursor) {
          pageInfo { hasNextPage endCursor }
          nodes {
            id
            author { login }
            authorAssociation
            body
            createdAt
            url
            reactionGroups {
              content
              reactors { totalCount }
            }
          }
        }
      }
    }
  }
}
"""


@dataclass
class ThreadEvent:
    author: str | None
    author_association: str | None
    body: str
    posted_at: datetime | None
    reactions: dict[str, int]
    permalink: str | None
    is_opening_post: bool = False


def _parse_reactions(groups: list[dict[str, Any]] | None) -> dict[str, int]:
    if not groups:
        return {}
    result: dict[str, int] = {}
    for group in groups:
        content = group.get("content")
        reactors = group.get("reactors") or {}
        count = reactors.get("totalCount", 0)
        if content and count:
            result[str(content)] = int(count)
    return result


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class GitHubIngestionService:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def ingest_discussions(
        self, conn: Connection, repo: str, discussion_numbers: list[int]
    ) -> list[dict[str, Any]]:
        owner, name = repo.split("/", 1)
        results: list[dict[str, Any]] = []
        async with httpx.AsyncClient(timeout=60.0) as client:
            for number in discussion_numbers:
                result = await self._ingest_one(client, conn, owner, name, repo, number)
                results.append(result)
        return results

    async def _ingest_one(
        self,
        client: httpx.AsyncClient,
        conn: Connection,
        owner: str,
        name: str,
        repo: str,
        number: int,
    ) -> dict[str, Any]:
        meta = await self._graphql(
            client, DISCUSSION_META_QUERY, {"owner": owner, "name": name, "number": number}
        )
        discussion = meta["repository"]["discussion"]
        if discussion is None:
            raise ValueError(f"Discussion #{number} not found in {repo}")

        source_ref = f"{repo}#{number}"
        platform_status = self._platform_status(discussion)
        total_comment_count = discussion["comments"]["totalCount"]

        events, partial = await self._fetch_events(client, owner, name, number, discussion)
        fetched_comment_count = sum(1 for e in events if not e.is_opening_post)

        with conn.transaction():
            conn.execute(
                """
                INSERT INTO cases (
                  source_type, source_ref, url, title, opened_at, platform_status,
                  total_comment_count, fetched_comment_count, partial_visibility
                ) VALUES (
                  'github_discussions', %s, %s, %s, %s, %s, %s, %s, %s
                )
                ON CONFLICT (source_type, source_ref) DO UPDATE SET
                  url = EXCLUDED.url,
                  title = EXCLUDED.title,
                  opened_at = EXCLUDED.opened_at,
                  platform_status = EXCLUDED.platform_status,
                  total_comment_count = EXCLUDED.total_comment_count,
                  fetched_comment_count = EXCLUDED.fetched_comment_count,
                  partial_visibility = EXCLUDED.partial_visibility,
                  ingested_at = now()
                RETURNING id
                """,
                (
                    source_ref,
                    discussion["url"],
                    discussion["title"],
                    _parse_dt(discussion["createdAt"]),
                    platform_status,
                    total_comment_count,
                    fetched_comment_count,
                    partial,
                ),
            )
            row = conn.execute(
                "SELECT id FROM cases WHERE source_type = 'github_discussions' AND source_ref = %s",
                (source_ref,),
            ).fetchone()
            case_id = row["id"]
            conn.execute("DELETE FROM case_events WHERE case_id = %s", (case_id,))

            for ordinal, event in enumerate(events, start=1):
                conn.execute(
                    """
                    INSERT INTO case_events (
                      case_id, author, author_association, body, posted_at,
                      reactions, permalink, ordinal
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        case_id,
                        event.author,
                        event.author_association,
                        event.body,
                        event.posted_at,
                        json.dumps(event.reactions),
                        event.permalink,
                        ordinal,
                    ),
                )

        return {
            "source_ref": source_ref,
            "case_id": case_id,
            "fetched_comment_count": fetched_comment_count,
            "total_comment_count": total_comment_count,
            "partial_visibility": partial,
        }

    def _platform_status(self, discussion: dict[str, Any]) -> str | None:
        if discussion.get("answer"):
            return "Answered"
        if discussion.get("closed"):
            return "Closed"
        return None

    async def _fetch_events(
        self,
        client: httpx.AsyncClient,
        owner: str,
        name: str,
        number: int,
        discussion: dict[str, Any],
    ) -> tuple[list[ThreadEvent], bool]:
        cap_comments = self.settings.ingest_comment_cap
        cap_chars = self.settings.ingest_char_cap

        events: list[ThreadEvent] = [
            ThreadEvent(
                author=(discussion.get("author") or {}).get("login"),
                author_association=discussion.get("authorAssociation"),
                body=discussion.get("body") or "",
                posted_at=_parse_dt(discussion.get("createdAt")),
                reactions={},
                permalink=discussion.get("url"),
                is_opening_post=True,
            )
        ]
        char_count = len(discussion.get("title") or "") + len(events[0].body)
        comment_count = 0
        partial = False

        cursor: str | None = None
        while True:
            page = await self._graphql(
                client,
                COMMENTS_PAGE_QUERY,
                {"owner": owner, "name": name, "number": number, "cursor": cursor},
            )
            comments = page["repository"]["discussion"]["comments"]
            for node in comments["nodes"]:
                expanded = await self._expand_comment(client, owner, name, number, node)
                for event in expanded:
                    if comment_count >= cap_comments or char_count + len(event.body) > cap_chars:
                        return events, True
                    events.append(event)
                    char_count += len(event.body)
                    comment_count += 1

            if not comments["pageInfo"]["hasNextPage"]:
                break
            cursor = comments["pageInfo"]["endCursor"]

        total = discussion["comments"]["totalCount"]
        if comment_count < total:
            partial = True
        return events, partial

    async def _expand_comment(
        self,
        client: httpx.AsyncClient,
        owner: str,
        name: str,
        number: int,
        node: dict[str, Any],
    ) -> list[ThreadEvent]:
        events = [self._node_to_event(node)]
        replies = node.get("replies") or {}
        all_reply_nodes = list(replies.get("nodes") or [])

        cursor = replies.get("pageInfo", {}).get("endCursor")
        comment_id = node.get("id")
        while replies.get("pageInfo", {}).get("hasNextPage") and comment_id:
            page = await self._graphql(
                client,
                REPLIES_QUERY,
                {
                    "owner": owner,
                    "name": name,
                    "number": number,
                    "commentId": comment_id,
                    "cursor": cursor,
                },
            )
            reply_conn = page["repository"]["discussion"]["comment"]["replies"]
            all_reply_nodes.extend(reply_conn.get("nodes") or [])
            if not reply_conn["pageInfo"]["hasNextPage"]:
                break
            cursor = reply_conn["pageInfo"]["endCursor"]

        for reply in all_reply_nodes:
            events.append(self._node_to_event(reply))
        return events

    def _node_to_event(self, node: dict[str, Any]) -> ThreadEvent:
        return ThreadEvent(
            author=(node.get("author") or {}).get("login"),
            author_association=node.get("authorAssociation"),
            body=node.get("body") or "",
            posted_at=_parse_dt(node.get("createdAt")),
            reactions=_parse_reactions(node.get("reactionGroups")),
            permalink=node.get("url"),
        )

    async def _graphql(
        self, client: httpx.AsyncClient, query: str, variables: dict[str, Any]
    ) -> dict[str, Any]:
        if not self.settings.github_token:
            raise ValueError("GITHUB_TOKEN is not configured")
        response = await client.post(
            "https://api.github.com/graphql",
            headers={
                "Authorization": f"Bearer {self.settings.github_token}",
                "Content-Type": "application/json",
            },
            json={"query": query, "variables": variables},
        )
        response.raise_for_status()
        payload = response.json()
        if payload.get("errors"):
            raise ValueError(payload["errors"][0].get("message", "GitHub GraphQL error"))
        return payload["data"]
