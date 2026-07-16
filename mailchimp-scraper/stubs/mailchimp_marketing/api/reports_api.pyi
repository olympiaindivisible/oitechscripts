class ReportsApi:
    def get_campaign_open_details(
        self, campaign_id: str, offset: int, count: int, fields: list[str]
    ) -> dict[str, object] | object: ...
    def get_campaign_click_details(
        self, campaign_id: str, offset: int, count: int, fields: list[str]
    ) -> dict[str, object] | object: ...
    def get_subscribers_info(
        self, campaign_id: str, link_id: str, offset: int, count: int, fields: list[str]
    ) -> dict[str, object] | object: ...
