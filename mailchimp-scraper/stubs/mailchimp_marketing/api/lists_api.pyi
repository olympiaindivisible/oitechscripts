class ListsApi:
    def get_segment_members_list(
        self, list_id: str, segment_id: str, offset: int, count: int, fields: list[str]
    ) -> dict[str, object] | object: ...
