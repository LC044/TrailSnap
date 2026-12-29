"""Schemas for the in-app 2026 annual album report (story chapter)."""

from typing import List, Optional

from pydantic import BaseModel, Field


class AnnualStoryMeta(BaseModel):
    year: int
    generatedAt: str
    source: str = "TrailSnap"
    totalPhotosAll: int = 0


class AnnualStoryTotals(BaseModel):
    photos: int
    videos: int = 0
    cities: int = 0
    distanceKm: int = 0
    tickets: int = 0
    unlocated: int = 0
    located: int = 0
    totalPhotosAll: int = 0
    screenshots: int = 0
    distanceSource: str = "none"


class AnnualStoryWallItem(BaseModel):
    src: str
    width: int
    height: int
    alt: str
    date: str
    dateShort: str
    dateDot: str
    no: str
    sub: str
    label: str
    ratio: str


class AnnualStoryWall(BaseModel):
    kicker: str
    total: str
    count: int
    sub: str
    items: List[AnnualStoryWallItem]


class AnnualStoryAsset(BaseModel):
    src: str
    width: int
    height: int
    alt: str
    date: str
    dateShort: str
    dateDot: str
    dateFull: str = ""


class AnnualStoryCover(AnnualStoryAsset):
    caption: str


class AnnualStoryHero(BaseModel):
    volume: str
    sideNote: str
    lede: str
    stageNote: str
    cover: AnnualStoryCover
    coverSub: AnnualStoryCover


class AnnualStoryStat(BaseModel):
    idx: str
    label: str
    value: int
    display: str
    unit: str
    desc: str


class AnnualStoryTickerItem(BaseModel):
    value: str
    label: str


class AnnualStoryOverview(BaseModel):
    kicker: str
    subline: str
    stamp: str
    collage: List[AnnualStoryCover]
    stats: List[AnnualStoryStat]
    ticker: List[AnnualStoryTickerItem]
    shutterCount: int = 0
    shutterUnit: str = "次快门"


class AnnualStoryMonth(BaseModel):
    cover: Optional[AnnualStoryAsset] = None
    m: int
    count: int
    note: str


class AnnualStoryInsight(BaseModel):
    top: str
    b: str
    val: str
    unit: str
    title: str
    desc: str


class AnnualStoryRhythm(BaseModel):
    peakIdx: int
    peakMonthName: str
    peakCount: int
    peakShare: float
    aside: str
    peakLabel: str
    peakNote: str
    max: int
    insights: List[AnnualStoryInsight]


class AnnualStoryCalendar(BaseModel):
    activeDays: int
    days: List[str]
    bestDay: str
    bestDayCount: int
    frames: List[AnnualStoryAsset] = Field(default_factory=list)


class AnnualStoryColor(BaseModel):
    examples: List[AnnualStoryAsset] = []
    key: str
    name: str
    en: str
    hex: str
    fg: str
    pct: int
    text: str
    where: str


class AnnualStoryTempChip(BaseModel):
    label: str
    value: str
    note: str


class AnnualStoryPalette(BaseModel):
    metaRight: str
    headlineHtml: str
    aside: str
    tempChip: AnnualStoryTempChip
    colors: List[AnnualStoryColor]


class AnnualStoryCity(BaseModel):
    alternates: List[AnnualStoryAsset] = []
    lat: Optional[float] = None
    lng: Optional[float] = None
    id: str
    name: str
    en: str
    x: float
    y: float
    pos: str
    lx: float = 0
    ly: float = 0
    major: bool = False
    photos: int
    days: int
    share: float
    coord: str
    tags: List[str]
    note: str
    firstDate: str = ""
    passing: bool = False
    cover: Optional[AnnualStoryAsset] = None


class AnnualStoryTicket(BaseModel):
    code: str = ""
    from_: str = Field("", alias="from")
    to: str = ""
    km: float = 0
    date: str = ""

    model_config = {"populate_by_name": True}


class AnnualStoryExtreme(BaseModel):
    label: str
    city: str
    val: str


class AnnualStoryFar(BaseModel):
    label: str
    value: str
    sub: str


class AnnualStoryCities(BaseModel):
    metaRight: str
    headlineHtml: str
    intro: str
    mapLabel: str
    mapCoord: str
    legendText: str
    list: List[AnnualStoryCity]
    defaultId: str
    route: List[str]
    extremes: List[AnnualStoryExtreme]
    far: AnnualStoryFar
    tickets: List[AnnualStoryTicket] = []


class AnnualStoryFeature(BaseModel):
    id: str = ""
    src: str
    width: int
    height: int
    alt: str
    dateDot: str
    dateFull: str
    code: str
    title: str
    titleHtml: str
    desc: str
    captionLeft: str
    captionRight: str
    dateLine: str
    exif: List[str]
    foot: List[str]
    note: str


class AnnualStoryGalleryItem(AnnualStoryAsset):
    title: str
    desc: str
    tag: str


class AnnualStoryLightboxItem(BaseModel):
    src: str
    alt: str
    title: str
    desc: str
    meta: str


class AnnualStoryPhotosChapter(BaseModel):
    metaRight: str
    selectedCount: int
    feature: AnnualStoryFeature
    gallery: List[AnnualStoryGalleryItem]
    lightbox: List[AnnualStoryLightboxItem]
    candidates: List[AnnualStoryFeature] = []


class AnnualStoryRadarItem(BaseModel):
    label: str
    value: int


class AnnualStoryPersonaFact(BaseModel):
    value: str
    label: str


class AnnualStoryPersona(BaseModel):
    subject: str = ""
    nameHtml: str
    flatName: str
    en: str
    desc: str
    tags: List[str]
    serial: str
    radar: List[AnnualStoryRadarItem]
    facts: List[AnnualStoryPersonaFact]
    keywords: List[str]
    quote: str
    disclaimer: str


class AnnualStoryStripItem(BaseModel):
    zh: str
    en: str


class AnnualStoryOutro(BaseModel):
    bookends: List[AnnualStoryAsset] = []
    footNote: str
    strip: List[AnnualStoryStripItem]
    shareText: str


class AnnualStoryPerson(BaseModel):
    """A selection of portraits or shared photos."""

    name: str
    photoCount: int
    days: int
    cityCount: int = 0
    cities: List[str] = []
    topCity: str = ""
    share: float = 0
    cover: AnnualStoryAsset
    gallery: List[AnnualStoryAsset] = []
    lede: str
    lines: List[str] = []
    quote: str = ""


class AnnualStoryData(BaseModel):
    meta: AnnualStoryMeta
    totals: AnnualStoryTotals
    wall: AnnualStoryWall
    hero: AnnualStoryHero
    overview: AnnualStoryOverview
    months: List[AnnualStoryMonth]
    calendar: AnnualStoryCalendar
    rhythm: AnnualStoryRhythm
    palette: AnnualStoryPalette
    cities: AnnualStoryCities
    photos: AnnualStoryPhotosChapter
    persona: AnnualStoryPersona
    person: Optional[AnnualStoryPerson] = None
    companions: List[AnnualStoryPerson] = []
    outro: AnnualStoryOutro


class AnnualStoryYears(BaseModel):
    years: List[int]
    latestYear: Optional[int] = None


class AnnualStoryWallPayload(BaseModel):
    """Fast entrance payload: only the photo wall for one year."""

    year: int
    wall: AnnualStoryWall


class AnnualStoryYearBrief(BaseModel):
    year: int
    photos: int = 0
    screenshots: int = 0
    videos: int = 0
    activeDays: int = 0
    cities: int = 0
    located: int = 0
    peakMonth: int = 0
    distanceKm: int = 0
    keywords: List[str] = []


class AnnualStoryCompare(BaseModel):
    pairs: List[List[AnnualStoryAsset]] = []
    year: int
    previousYear: Optional[int] = None
    current: AnnualStoryYearBrief
    previous: Optional[AnnualStoryYearBrief] = None
    newCities: List[str] = []
    goneCities: List[str] = []


class AnnualStoryTimelineYear(BaseModel):
    """One year on the multi-year wall / timeline."""

    year: int
    photos: int = 0
    activeDays: int = 0
    cities: int = 0
    distanceKm: int = 0
    keywords: List[str] = []
    topPhotos: List[AnnualStoryAsset] = []


class AnnualRevisit(BaseModel):
    days: int
    withinMeters: int
    city: str
    frames: List[AnnualStoryAsset]


class AnnualStoryTimeline(BaseModel):
    """Cross-year retrospective: a photo wall row per year plus a glowing timeline."""

    revisit: Optional[AnnualRevisit] = None
    years: List[AnnualStoryTimelineYear] = []  # ascending
    yearCount: int = 0
    totalPhotos: int = 0
    totalActiveDays: int = 0
    spanDays: int = 0
    latestYear: Optional[int] = None