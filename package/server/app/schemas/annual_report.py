from typing import List, Optional
from datetime import datetime
from pydantic import BaseModel

from app.schemas.photo import Photo


class UserInfo(BaseModel):
    nickname: str
    avatarUrl: str

class TimeMetrics(BaseModel):
    totalPhotos: int
    accompanyDays: int
    firstPhotoDate: Optional[str] = None
    lastPhotoDate: Optional[str] = None
    lateNightPhotoCount: Optional[int] = 0
    photoDates: List[str] = []

class CategoryDistributionItem(BaseModel):
    name: str
    value: int

class MemoryMetrics(BaseModel):
    categoryDistribution: List[CategoryDistributionItem]
    topPersonName: str
    topPersonCount: int
    topLocation: str
    maxPhotoDay: str
    maxPhotoDayCount: int
    topFeature: str
    topFeatureCount: int
    topMake: str
    topModel: str
    topMakeModelCount: int

class CarouselGroup(BaseModel):
    id: str
    locationName: str
    photos: List[str]

class EmotionMetrics(BaseModel):
    livePhotos: int
    backupPhotos: int
    totalVideoDuration: float
    cameraPhotos: int
    emotionCarouselGroups: List[CarouselGroup]

class TopCity(BaseModel):
    cityName: str
    photoCount: int
    provinceName: str

class LocationPoint(BaseModel):
    lng: float
    lat: float
    name: str
    count: int
    coverUrl: Optional[str] = None

class LocationMetrics(BaseModel):
    lightenProvinceNum: int
    lightenCityNum: int
    topCities: List[TopCity]
    locationPoints: List[LocationPoint]
    farthestCity: Optional[str] = None
    farthestDistance: Optional[int] = 0
    farthestCityPhotos: List[Photo] = []

class SeasonData(BaseModel):
    seasonName: str
    photoCount: int
    topTag: str
    representativePhoto: str
    highlight: str
    shootMonth: str

class SeasonMetrics(BaseModel):
    seasonList: List[SeasonData]

class MonthlyExpense(BaseModel):
    month: str
    amount: float

class ExpenseMetrics(BaseModel):
    totalAmount: float
    totalCount: int
    averagePrice: float
    monthlyTrend: List[MonthlyExpense]
    totalAmountLastYear: Optional[float] = 0.0
    monthlyTrendLastYear: List[MonthlyExpense] = []
    maxExpenseTicket: Optional[str] = None
    maxExpenseAmount: Optional[float] = 0

class MonthlyFrequency(BaseModel):
    month: str
    count: int

class RouteStats(BaseModel):
    route: str
    count: int

class DestinationStats(BaseModel):
    city: str
    count: int

class TripTypeDistribution(BaseModel):
    workday: int
    weekend: int
    holiday: int

class TravelBehaviorMetrics(BaseModel):
    monthlyFrequency: List[MonthlyFrequency]
    topRoutes: List[RouteStats]
    topDestinations: List[DestinationStats]
    tripTypeDistribution: TripTypeDistribution

class ComprehensiveMetrics(BaseModel):
    totalMileage: int
    costPerKm: float

class TransportAnalysisMetrics(BaseModel):
    behavior: TravelBehaviorMetrics
    comprehensive: ComprehensiveMetrics

class TicketDetail(BaseModel):
    id: str
    train_code: str
    departure_station: str
    arrival_station: str
    date_time: datetime
    price: float
    seat_type: str
    name: str

class EasterEggTags(BaseModel):
    main: str
    sub: List[str]

class EasterEgg(BaseModel):
    bestPhotoUrl: str
    bestPhotoDate: str
    tags: EasterEggTags

class AnnualReportData(BaseModel):
    year: int
    user: UserInfo
    time: TimeMetrics
    memory: MemoryMetrics
    emotion: EmotionMetrics
    location: LocationMetrics
    season: SeasonMetrics
    easterEgg: EasterEgg
    expense: Optional[ExpenseMetrics] = None
    travelBehavior: Optional[TravelBehaviorMetrics] = None
    comprehensive: Optional[ComprehensiveMetrics] = None
    transportAnalysis: Optional[TransportAnalysisMetrics] = None


# ==================== 2026 Immersive Story Report Schemas ====================

class YearAvailabilityItem(BaseModel):
    year: int
    photoCount: int
    cameraCount: int = 0


class AnnualYearsResponse(BaseModel):
    defaultYear: int
    years: List[YearAvailabilityItem]
    lifetimePhotos: int = 0


class StoryPhotoCard(BaseModel):
    id: str
    thumbnailUrl: str
    previewUrl: str
    takenAt: Optional[str] = None
    dateLabel: Optional[str] = None
    timeLabel: Optional[str] = None
    city: Optional[str] = None
    province: Optional[str] = None
    camera: Optional[str] = None
    focalLength: Optional[str] = None
    narrative: Optional[str] = None
    memoryScore: Optional[float] = None
    qualityScore: Optional[float] = None
    dominantHex: Optional[str] = None
    isLive: bool = False
    width: Optional[int] = None
    height: Optional[int] = None
    vectorScore: Optional[float] = None
    semanticTheme: Optional[str] = None


class StoryUserProfile(BaseModel):
    id: str
    username: str
    nickname: str
    avatarUrl: str
    companionDaysTotal: int
    firstEverDate: Optional[str] = None
    firstEverYear: Optional[int] = None
    lifetimePhotos: int


class StoryOverviewMetrics(BaseModel):
    totalAssets: int
    cameraPhotos: int
    livePhotos: int
    videos: int
    videoDurationSec: float
    screenshots: int
    collections: int
    panoramas: int
    totalSizeBytes: int
    lastYearTotal: int
    yoyGrowthPct: Optional[float] = None
    coverPhotos: List[StoryPhotoCard] = []


class StoryBookendsMetrics(BaseModel):
    firstPhoto: Optional[StoryPhotoCard] = None
    lastPhoto: Optional[StoryPhotoCard] = None
    spanDays: int = 0


class MonthlyPhotoStat(BaseModel):
    month: int
    totalCount: int
    cameraCount: int
    coverUrl: Optional[str] = None


class DailyCountItem(BaseModel):
    date: str
    count: int
    level: int


class StoryRhythmMetrics(BaseModel):
    activeDays: int
    totalDaysInYear: int
    coveragePct: float
    monthlyCounts: List[MonthlyPhotoStat] = []
    peakMonth: int = 1
    peakMonthCount: int = 0
    dailyHeatmap: List[DailyCountItem] = []
    longestStreakDays: int = 0
    streakStart: Optional[str] = None
    streakEnd: Optional[str] = None
    longestGapDays: int = 0
    gapStart: Optional[str] = None
    gapEnd: Optional[str] = None
    comebackPhoto: Optional[StoryPhotoCard] = None


class StoryCircadianMetrics(BaseModel):
    hourlyCounts: List[int] = []
    peakHour: int = 16
    peakHourCount: int = 0
    earlyDawnCount: int = 0
    daytimeCount: int = 0
    goldenHourCount: int = 0
    blueHourNightCount: int = 0
    lateNightCount: int = 0
    timePersona: str = "光影漫游者"
    timePersonaSubtitle: str = ""
    latestNightPhoto: Optional[StoryPhotoCard] = None
    earliestDawnPhoto: Optional[StoryPhotoCard] = None


class StorySeasonItem(BaseModel):
    key: str
    name: str
    title: str
    poem: str
    monthsLabel: str
    photoCount: int
    cameraCount: int
    topCity: Optional[str] = None
    topTags: List[str] = []
    dominantHex: str
    photos: List[StoryPhotoCard] = []


class StorySeasonsMetrics(BaseModel):
    favoriteSeason: str = "春"
    items: List[StorySeasonItem] = []


class MoodDistributionItem(BaseModel):
    mood: str
    label: str
    count: int
    ratio: float


class PaletteSwatch(BaseModel):
    key: str
    hex: str
    poeticName: str
    enName: str
    description: str
    count: int
    ratio: float
    samplePhotos: List[StoryPhotoCard] = []


class StorySpectrumMetrics(BaseModel):
    analyzedCount: int = 0
    avgBrightness: float = 0.5
    avgSaturation: float = 0.35
    dominantMood: str = "warm"
    moodTitle: str = "琥珀暖阳 · 温柔底色"
    moodSubtitle: str = ""
    moodDistribution: List[MoodDistributionItem] = []
    palette: List[PaletteSwatch] = []


class SubjectTagStat(BaseModel):
    name: str
    count: int
    ratio: float
    coverPhoto: Optional[StoryPhotoCard] = None


class StorySubjectsMetrics(BaseModel):
    headline: str
    subheadline: str
    topTags: List[SubjectTagStat] = []
    moonCount: int = 0
    petCount: int = 0
    foodCount: int = 0
    portraitCount: int = 0
    landscapeCount: int = 0


class StoryCityItem(BaseModel):
    city: str
    province: str = ""
    photoCount: int
    activeDays: int
    lat: Optional[float] = None
    lng: Optional[float] = None
    coverUrl: Optional[str] = None


class StoryFootprintsMetrics(BaseModel):
    countryCount: int = 0
    provinceCount: int = 0
    cityCount: int = 0
    districtCount: int = 0
    sceneCount: int = 0
    homeCity: Optional[str] = None
    homeCityLat: Optional[float] = None
    homeCityLng: Optional[float] = None
    topCities: List[StoryCityItem] = []
    mapPoints: List[LocationPoint] = []
    farthestCity: Optional[str] = None
    farthestProvince: Optional[str] = None
    farthestDistanceKm: int = 0
    farthestFirstVisitDate: Optional[str] = None
    farthestPhotos: List[StoryPhotoCard] = []
    photoTrajectoryKm: int = 0


class CommemorativeTicketItem(BaseModel):
    id: str
    ticketType: str  # 'train' | 'flight'
    code: str
    fromName: str
    toName: str
    dateTime: str
    dateLabel: str
    timeLabel: str
    seatOrClass: str = ""
    mileageKm: int = 0
    durationMin: int = 0
    price: float = 0.0
    passenger: str = ""
    badge: str = ""


class StoryJourneyMetrics(BaseModel):
    hasTickets: bool = False
    trainCount: int = 0
    trainMileageKm: int = 0
    trainDurationMin: int = 0
    trainAmount: float = 0.0
    flightCount: int = 0
    flightMileageKm: int = 0
    flightDurationMin: int = 0
    flightAmount: float = 0.0
    totalTrips: int = 0
    totalMileageKm: int = 0
    totalHours: float = 0.0
    totalAmount: float = 0.0
    earthCircles: float = 0.0
    moonProgressPct: float = 0.0
    stationOrAirportCount: int = 0
    favoriteTrainPrefix: Optional[str] = None
    workdayTrips: int = 0
    weekendTrips: int = 0
    topRoutes: List[RouteStats] = []
    monthlyTrips: List[MonthlyFrequency] = []
    featuredTickets: List[CommemorativeTicketItem] = []


class AvatarFaceCrop(BaseModel):
    photoId: str
    faceRect: Optional[List[float]] = None


class CompanionItem(BaseModel):
    name: str
    photoCount: int
    activeDays: int
    citiesTogether: List[str] = []
    firstTogetherDate: Optional[str] = None
    lastTogetherDate: Optional[str] = None
    avatarFace: Optional[AvatarFaceCrop] = None
    samplePhotos: List[StoryPhotoCard] = []


class StoryCompanionsMetrics(BaseModel):
    namedPeopleCount: int = 0
    totalFacePhotos: int = 0
    topCompanions: List[CompanionItem] = []


class StoryMemoryCard(BaseModel):
    id: str
    title: str
    story: Optional[str] = None
    dateRange: str
    photoCount: int = 0
    coverUrl: Optional[str] = None


class DiarySnippet(BaseModel):
    day: str
    caption: str
    photoCount: int = 0


class ChapterSnippet(BaseModel):
    title: str
    period: str
    summary: Optional[str] = None


class StoryHighlightsMetrics(BaseModel):
    busiestDay: Optional[str] = None
    busiestDayCount: int = 0
    busiestDayCity: Optional[str] = None
    busiestDayCaption: Optional[str] = None
    busiestDayPhotos: List[StoryPhotoCard] = []
    memoriesCount: int = 0
    featuredMemories: List[StoryMemoryCard] = []
    dailyFramesCount: int = 0
    diaryCaptions: List[DiarySnippet] = []
    activeChapters: List[ChapterSnippet] = []


class CameraGearItem(BaseModel):
    make: str
    model: str
    label: str
    count: int
    ratio: float


class FocalBucketItem(BaseModel):
    key: str
    label: str
    rangeDesc: str
    count: int
    ratio: float


class StoryCraftMetrics(BaseModel):
    cameraCount: int = 0
    topCameras: List[CameraGearItem] = []
    focalBuckets: List[FocalBucketItem] = []
    favoriteFocalLabel: Optional[str] = None
    masterpieces: List[StoryPhotoCard] = []
    quoteOfTheYear: Optional[str] = None
    quotePhoto: Optional[StoryPhotoCard] = None


class PersonaBadge(BaseModel):
    label: str
    detail: str


class StoryPersonaMetrics(BaseModel):
    title: str
    archetypeCode: str
    rarity: str
    summary: str
    keywords: List[str] = []
    badges: List[PersonaBadge] = []
    posterPhotos: List[StoryPhotoCard] = []


class TrajectoryStopItem(BaseModel):
    index: int
    month: int
    monthLabel: str
    dateRangeLabel: str
    city: str
    province: str = ""
    district: str = ""
    lat: float
    lng: float
    photoCount: int = 0
    curatedCount: int = 0
    isHomeBase: bool = False
    isFirstDiscovery: bool = False
    legDistanceKm: int = 0
    cumulativeDistanceKm: int = 0
    semanticTheme: str = "光影留痕"
    vectorConfidence: float = 0.0
    storyNote: str = ""
    heroPhoto: Optional[StoryPhotoCard] = None
    photos: List[StoryPhotoCard] = []


class TrajectoryMonthChapter(BaseModel):
    month: int
    monthLabel: str
    hasJourney: bool = False
    rawCount: int = 0
    curatedCount: int = 0
    filteredOutCount: int = 0
    cities: List[str] = []
    headline: str = ""
    semanticTheme: str = ""
    firstStopIndex: Optional[int] = None
    coverPhoto: Optional[StoryPhotoCard] = None
    photos: List[StoryPhotoCard] = []


class VectorThemeLensItem(BaseModel):
    key: str
    label: str
    subtitle: str
    matchCount: int = 0
    avgVectorScore: float = 0.0
    cities: List[str] = []
    photos: List[StoryPhotoCard] = []


class StoryTrajectoryMetrics(BaseModel):
    totalRawAssets: int = 0
    filteredScreenshotsAndClutter: int = 0
    curatedHighValueCount: int = 0
    vectorDimension: int = 512
    vectorModel: str = "chinese-clip-ViT-B-16"
    activeMonthsCount: int = 0
    totalStopsCount: int = 0
    trajectoryDistanceKm: int = 0
    stops: List[TrajectoryStopItem] = []
    months: List[TrajectoryMonthChapter] = []
    vectorLenses: List[VectorThemeLensItem] = []


class AnnualVectorSearchResponse(BaseModel):
    year: int
    query: str
    mode: str = "clip-prototype-vector"
    matchedTheme: Optional[str] = None
    totalCuratedPool: int = 0
    results: List[StoryPhotoCard] = []


class AnnualStoryReport(BaseModel):
    year: int
    reportSerial: str
    generatedAt: str
    hasAnyPhotos: bool
    user: StoryUserProfile
    overview: StoryOverviewMetrics
    bookends: StoryBookendsMetrics
    rhythm: StoryRhythmMetrics
    circadian: StoryCircadianMetrics
    seasons: StorySeasonsMetrics
    spectrum: StorySpectrumMetrics
    subjects: StorySubjectsMetrics
    footprints: StoryFootprintsMetrics
    trajectory: StoryTrajectoryMetrics = StoryTrajectoryMetrics()
    journey: StoryJourneyMetrics
    companions: StoryCompanionsMetrics
    highlights: StoryHighlightsMetrics
    craft: StoryCraftMetrics
    persona: StoryPersonaMetrics
