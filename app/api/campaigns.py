from fastapi import APIRouter, status
from sqlalchemy import select

from app.api.deps import CatalogDep, KeitaroDep, SessionDep, SettingsDep
from app.errors import NotFoundError
from app.models import Campaign
from app.schemas import CampaignCreate, CampaignDetail, CampaignSummary
from app.services.campaign_creator import create_campaign
from app.services.sync import sync_campaign

router = APIRouter(prefix="/campaigns", tags=["campaigns"])


@router.get("", summary="Campaigns of the API key owner, straight from Keitaro")
async def list_campaigns(keitaro: KeitaroDep, settings: SettingsDep) -> list[CampaignSummary]:
    campaigns = await keitaro.list_campaigns()
    return [
        CampaignSummary.from_keitaro(campaign, settings.campaign_admin_url(campaign.id))
        for campaign in campaigns
    ]


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Create a campaign with a geo stream to Google and a stream to the offer",
)
async def create(
    data: CampaignCreate,
    session: SessionDep,
    keitaro: KeitaroDep,
    catalog: CatalogDep,
    settings: SettingsDep,
) -> CampaignDetail:
    campaign = await create_campaign(session, keitaro, catalog, settings, data)
    return CampaignDetail.from_model(campaign, settings.campaign_admin_url(campaign.keitaro_id))


@router.get(
    "/{campaign_id}", summary="Campaign streams as the wrapper knows them (no Keitaro call)"
)
async def get_campaign(
    campaign_id: int, session: SessionDep, settings: SettingsDep
) -> CampaignDetail:
    campaign = await session.scalar(select(Campaign).where(Campaign.keitaro_id == campaign_id))
    if campaign is None:
        raise NotFoundError(f"Campaign {campaign_id} has not been fetched from Keitaro yet")
    return CampaignDetail.from_model(campaign, settings.campaign_admin_url(campaign_id))


@router.post("/{campaign_id}/sync", summary="Fetch streams from Keitaro")
async def sync(
    campaign_id: int,
    session: SessionDep,
    keitaro: KeitaroDep,
    catalog: CatalogDep,
    settings: SettingsDep,
) -> CampaignDetail:
    campaign = await sync_campaign(session, keitaro, catalog, campaign_id)
    return CampaignDetail.from_model(campaign, settings.campaign_admin_url(campaign_id))
