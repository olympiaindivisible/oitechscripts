from mailchimp_marketing.api.campaigns_api import CampaignsApi as CampaignsApi
from mailchimp_marketing.api.lists_api import ListsApi as ListsApi
from mailchimp_marketing.api.reports_api import ReportsApi as ReportsApi

class Client:
    campaigns: CampaignsApi
    lists: ListsApi
    reports: ReportsApi
    def __init__(self, config: dict = {}) -> None: ...
