# Copyright 2017-present, Facebook, Inc.
# All rights reserved.
"""
Sample code for MonkeyType demonstration exercise at PyCon 2018.

"""
from datetime import datetime
import enum
from typing import (
    Collection, Dict, Generic, List, NamedTuple, NewType, Optional, TypeVar
)


UserId = NewType("UserId", int)
FeedEntryId = NewType("FeedEntryId", int)
InboxEventId = NewType("InboxEventId", int)


class FeedEntry:

    def __init__(
        self, id: FeedEntryId, user_id: UserId, caption: str, published: datetime
    ) -> None:
        self.id = id
        self.user_id = user_id
        self.caption = caption
        self.published = published


class User:

    def __init__(self, id: UserId, name: str, following: List[UserId]) -> None:
        self.id = id
        self.name = name
        self.following = following


class EventType(enum.Enum):
    COMMENTED = "commented"
    FOLLOWED = "followed"
    LIKED = "liked"


class InboxEvent:
    type: EventType

    def __init__(self, id: InboxEventId, user_id: UserId, published: datetime) -> None:
        self.id = id
        self.user_id = user_id
        self.published = published


class CommentedEvent(InboxEvent):
    type = EventType.COMMENTED

    def __init__(
        self,
        id: InboxEventId,
        user_id: UserId,
        published: datetime,
        feedentry_id: FeedEntryId,
        commenter_id: UserId,
        comment_text: str,
    ) -> None:
        super().__init__(id, user_id, published)
        self.feedentry_id = feedentry_id
        self.commenter_id = commenter_id
        self.comment_text = comment_text


class LikedEvent(InboxEvent):
    type = EventType.LIKED

    def __init__(
        self,
        id: InboxEventId,
        user_id: UserId,
        published: datetime,
        feedentry_id: FeedEntryId,
        liker_id: UserId,
    ) -> None:
        super().__init__(id, user_id, published)
        self.feedentry_id = feedentry_id
        self.liker_id = liker_id


class FollowedEvent(InboxEvent):
    type = EventType.FOLLOWED

    def __init__(
        self,
        id: InboxEventId,
        user_id: UserId,
        published: datetime,
        follower_id: UserId,
    ) -> None:
        super().__init__(id, user_id, published)
        self.follower_id = follower_id


class RepoInterface:

    def get_feed_entries_by_ids(
        self, ids: Collection[FeedEntryId]
    ) -> Dict[FeedEntryId, Optional[FeedEntry]]:
        raise NotImplementedError()

    def get_feed_entries_for_user_id(self, user_id: UserId) -> List[FeedEntry]:
        raise NotImplementedError()

    def get_users_by_ids(self, ids: Collection[UserId]) -> Dict[UserId, Optional[User]]:
        raise NotImplementedError()

    def get_inbox_events_for_user_id(self, user_id: UserId) -> List[InboxEvent]:
        raise NotImplementedError()


T = TypeVar("T", bound=InboxEvent)


class AggregatedItem(NamedTuple):
    type: EventType
    text: str
    published: datetime


class AggregatorInterface(Generic[T]):
    type: EventType

    def __init__(self, repo: RepoInterface) -> None:
        """TODO: Implement this function"""
        self.repo = repo
        self.events: List[T] = []

    def add(self, event: T) -> None:
        """TODO: Implement this function"""
        self.events.append(event)

    def aggregate(self) -> List[AggregatedItem]:
        """TODO: Implement this function"""
        if not self.events:
            return []
        
        # Group events by type and relevant identifiers
        grouped_events: Dict[tuple, List[T]] = {}
        
        for event in self.events:
            if hasattr(event, 'feedentry_id'):
                # Group by feed entry for LIKED and COMMENTED events
                key = (event.type, event.feedentry_id)
            else:
                # Group by type only for FOLLOWED events
                key = (event.type,)
            
            if key not in grouped_events:
                grouped_events[key] = []
            grouped_events[key].append(event)
        
        aggregated_items = []
        
        for key, events_group in grouped_events.items():
            event_type = key[0]
            
            # Sort events by published date (most recent first)
            events_group.sort(key=lambda e: e.published, reverse=True)
            latest_published = events_group[0].published
            
            if event_type == EventType.LIKED:
                text = self._aggregate_liked_events(events_group)
            elif event_type == EventType.COMMENTED:
                text = self._aggregate_commented_events(events_group)
            elif event_type == EventType.FOLLOWED:
                text = self._aggregate_followed_events(events_group)
            else:
                text = f"{len(events_group)} events"
            
            aggregated_items.append(AggregatedItem(
                type=event_type,
                text=text,
                published=latest_published
            ))
        
        # Sort by published date (most recent first)
        aggregated_items.sort(key=lambda item: item.published, reverse=True)
        return aggregated_items
    
    def _aggregate_liked_events(self, events: List[T]) -> str:
        if len(events) == 1:
            event = events[0]
            liker_id = getattr(event, 'liker_id')
            users = self.repo.get_users_by_ids([liker_id])
            liker_name = users[liker_id].name if users[liker_id] else f"User {liker_id}"
            return f"{liker_name} liked your post"
        else:
            # Get first user's name and count others
            first_event = events[0]
            first_liker_id = getattr(first_event, 'liker_id')
            users = self.repo.get_users_by_ids([first_liker_id])
            first_name = users[first_liker_id].name if users[first_liker_id] else f"User {first_liker_id}"
            others_count = len(events) - 1
            return f"{first_name} and {others_count} others liked your post"
    
    def _aggregate_commented_events(self, events: List[T]) -> str:
        if len(events) == 1:
            event = events[0]
            commenter_id = getattr(event, 'commenter_id')
            users = self.repo.get_users_by_ids([commenter_id])
            commenter_name = users[commenter_id].name if users[commenter_id] else f"User {commenter_id}"
            return f"{commenter_name} commented on your post"
        else:
            # Get first user's name and count others
            first_event = events[0]
            first_commenter_id = getattr(first_event, 'commenter_id')
            users = self.repo.get_users_by_ids([first_commenter_id])
            first_name = users[first_commenter_id].name if users[first_commenter_id] else f"User {first_commenter_id}"
            others_count = len(events) - 1
            return f"{first_name} and {others_count} others commented on your post"
    
    def _aggregate_followed_events(self, events: List[T]) -> str:
        if len(events) == 1:
            event = events[0]
            follower_id = getattr(event, 'follower_id')
            users = self.repo.get_users_by_ids([follower_id])
            follower_name = users[follower_id].name if users[follower_id] else f"User {follower_id}"
            return f"{follower_name} followed you"
        else:
            # Get first user's name and count others
            first_event = events[0]
            first_follower_id = getattr(first_event, 'follower_id')
            users = self.repo.get_users_by_ids([first_follower_id])
            first_name = users[first_follower_id].name if users[first_follower_id] else f"User {first_follower_id}"
            others_count = len(events) - 1
            return f"{first_name} and {others_count} others followed you"
