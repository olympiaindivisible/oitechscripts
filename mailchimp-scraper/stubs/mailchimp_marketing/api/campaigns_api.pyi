class CampaignsApi:
    def list(
        self,
        status: str,
        offset: int,
        count: int,
        sort_field: str,
        sort_dir: str,
        fields: list[str],
    ) -> dict[str, object] | object: ...
