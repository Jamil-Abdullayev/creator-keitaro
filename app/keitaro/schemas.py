"""The subset of Keitaro Admin API responses the wrapper relies on."""

from pydantic import BaseModel, ConfigDict, Field


class KeitaroModel(BaseModel):
    model_config = ConfigDict(extra="ignore")


class KeitaroCampaign(KeitaroModel):
    id: int
    name: str
    alias: str
    state: str


class KeitaroStreamOffer(KeitaroModel):
    offer_id: int
    share: int
    state: str = "active"


class KeitaroStream(KeitaroModel):
    id: int
    campaign_id: int
    name: str
    type: str
    schema_: str | None = Field(default=None, alias="schema")
    position: int = 0
    state: str = "active"
    offers: list[KeitaroStreamOffer] = Field(default_factory=list)


class KeitaroOffer(KeitaroModel):
    id: int
    name: str
    state: str = "active"
    country: list[str] = Field(default_factory=list)


class KeitaroRef(KeitaroModel):
    """Group, domain or traffic source: all we need is to resolve a name to an id."""

    id: int
    name: str
    state: str = "active"
