import { Photo } from "./album";

export interface UserInfo {
  nickname: string;
  avatarUrl: string;
}

export interface TimeMetrics {
  totalPhotos: number;
  accompanyDays: number;
  firstPhotoDate?: string;
  lastPhotoDate?: string;
  lateNightPhotoCount?: number;
  photoDates: string[];
}

export interface MemoryMetrics {
  categoryDistribution: { name: string; value: number }[];
  topPersonName: string;
  topPersonCount: number;
  topLocation: string;
  maxPhotoDay: string; // Date string
  maxPhotoDayCount: number;
  topFeature: string;
  topFeatureCount: number;
  topMake: string;
  topModel: string;
  topMakeModelCount: number;
}

export interface CarouselGroup {
  id: string;
  locationName: string;
  photos: string[];
}

export interface EmotionMetrics {
  livePhotos: number;
  backupPhotos: number;
  cameraPhotos: number;
  totalVideoDuration: number; // 总视频播放时长（秒）
  emotionCarouselGroups: CarouselGroup[]; // New field for carousel
}

export interface LocationMetrics {
  lightenProvinceNum: number; // 年度点亮省份数量（核心）
  lightenCityNum: number;      // 年度点亮地级市数量（核心）
  topCities: Array<{           // 年度打卡TOP3城市（含照片数）
    cityName: string;
    photoCount: number;
    provinceName: string;
  }>;
  locationPoints: Array<{      // 地域点位列表（地图可视化用，含经纬度）
    lng: number;               // 经度
    lat: number;               // 纬度
    name: string;              // 地点名称
    count: number;             // 该地点拍摄照片数
    coverUrl?: string;         // 城市封面图
  }>;
  farthestCity: string; // 年度最远打卡城市
  farthestDistance: number; // 年度最远打卡城市距离（公里）
  farthestCityPhotos: Photo[]; // 年度最远打卡城市照片URL列表
}

export interface SeasonData {
  seasonName: '春' | '夏' | '秋' | '冬'; // 季节名称
  photoCount: number; // 该季节照片数量
  topTag: string; // 该季节TOP1智能标签（如春→“嫩芽”、夏→“蝉鸣”）
  representativePhoto: string; // 该季节代表性照片URL（取首图/高赞图）
  highlight: string; // 该季节核心亮点（人物/场景，如“和好友的12次夏日露营”）
  shootMonth: string; // 该季节高频拍摄月份（如“3-5月”）
}

export interface SeasonMetrics {
  seasonList: SeasonData[]; // 春/夏/秋/冬四季节数据数组
}

export interface EasterEgg {
  bestPhotoUrl: string;
  bestPhotoDate: string;
  tags: {
    main: string;
    sub: string[];
  };
}

export interface MonthlyExpense {
  month: string;
  amount: number;
}

export interface ExpenseMetrics {
  totalAmount: number;
  totalCount: number;
  averagePrice: number;
  monthlyTrend: MonthlyExpense[];
  totalAmountLastYear?: number;
  monthlyTrendLastYear?: MonthlyExpense[];
  maxExpenseTicket?: string;
  maxExpenseAmount?: number;
}

export interface MonthlyFrequency {
  month: string;
  count: number;
}

export interface RouteStats {
  route: string;
  count: number;
}

export interface DestinationStats {
  city: string;
  count: number;
}

export interface TripTypeDistribution {
  workday: number;
  weekend: number;
  holiday: number;
}

export interface TravelBehaviorMetrics {
  monthlyFrequency: MonthlyFrequency[];
  topRoutes: RouteStats[];
  topDestinations: DestinationStats[];
  tripTypeDistribution: TripTypeDistribution;
}

export interface ComprehensiveMetrics {
  totalMileage: number;
  costPerKm: number;
}

export interface TransportAnalysisMetrics {
  behavior: TravelBehaviorMetrics;
  comprehensive: ComprehensiveMetrics;
}

export interface TicketDetail {
  id: string;
  train_code: string;
  departure_station: string;
  arrival_station: string;
  date_time: string;
  price: number;
  seat_type: string;
  name: string;
}

export interface AnnualReportData {
  year: number;
  user: UserInfo;
  time: TimeMetrics;
  memory: MemoryMetrics;
  emotion: EmotionMetrics;
  location: LocationMetrics;
  season: SeasonMetrics;
  easterEgg: EasterEgg;
  expense?: ExpenseMetrics;
  travelBehavior?: TravelBehaviorMetrics;
  comprehensive?: ComprehensiveMetrics;
  transportAnalysis?: TransportAnalysisMetrics;
}

// ==================== 2026 Immersive Story Report Types ====================

export interface YearAvailabilityItem {
  year: number;
  photoCount: number;
  cameraCount: number;
}

export interface AnnualYearsResponse {
  defaultYear: number;
  years: YearAvailabilityItem[];
  lifetimePhotos: number;
}

export interface StoryPhotoCard {
  id: string;
  thumbnailUrl: string;
  previewUrl: string;
  takenAt?: string | null;
  dateLabel?: string | null;
  timeLabel?: string | null;
  city?: string | null;
  province?: string | null;
  camera?: string | null;
  focalLength?: string | null;
  narrative?: string | null;
  memoryScore?: number | null;
  qualityScore?: number | null;
  dominantHex?: string | null;
  isLive?: boolean;
  width?: number | null;
  height?: number | null;
  vectorScore?: number | null;
  semanticTheme?: string | null;
}

export interface StoryUserProfile {
  id: string;
  username: string;
  nickname: string;
  avatarUrl: string;
  companionDaysTotal: number;
  firstEverDate?: string | null;
  firstEverYear?: number | null;
  lifetimePhotos: number;
}

export interface StoryOverviewMetrics {
  totalAssets: number;
  cameraPhotos: number;
  livePhotos: number;
  videos: number;
  videoDurationSec: number;
  screenshots: number;
  collections: number;
  panoramas: number;
  totalSizeBytes: number;
  lastYearTotal: number;
  yoyGrowthPct?: number | null;
  coverPhotos: StoryPhotoCard[];
}

export interface StoryBookendsMetrics {
  firstPhoto?: StoryPhotoCard | null;
  lastPhoto?: StoryPhotoCard | null;
  spanDays: number;
}

export interface MonthlyPhotoStat {
  month: number;
  totalCount: number;
  cameraCount: number;
  coverUrl?: string | null;
}

export interface DailyCountItem {
  date: string;
  count: number;
  level: number;
}

export interface StoryRhythmMetrics {
  activeDays: number;
  totalDaysInYear: number;
  coveragePct: number;
  monthlyCounts: MonthlyPhotoStat[];
  peakMonth: number;
  peakMonthCount: number;
  dailyHeatmap: DailyCountItem[];
  longestStreakDays: number;
  streakStart?: string | null;
  streakEnd?: string | null;
  longestGapDays: number;
  gapStart?: string | null;
  gapEnd?: string | null;
  comebackPhoto?: StoryPhotoCard | null;
}

export interface StoryCircadianMetrics {
  hourlyCounts: number[];
  peakHour: number;
  peakHourCount: number;
  earlyDawnCount: number;
  daytimeCount: number;
  goldenHourCount: number;
  blueHourNightCount: number;
  lateNightCount: number;
  timePersona: string;
  timePersonaSubtitle: string;
  latestNightPhoto?: StoryPhotoCard | null;
  earliestDawnPhoto?: StoryPhotoCard | null;
}

export interface StorySeasonItem {
  key: 'spring' | 'summer' | 'autumn' | 'winter' | string;
  name: string;
  title: string;
  poem: string;
  monthsLabel: string;
  photoCount: number;
  cameraCount: number;
  topCity?: string | null;
  topTags: string[];
  dominantHex: string;
  photos: StoryPhotoCard[];
}

export interface StorySeasonsMetrics {
  favoriteSeason: string;
  items: StorySeasonItem[];
}

export interface MoodDistributionItem {
  mood: string;
  label: string;
  count: number;
  ratio: number;
}

export interface PaletteSwatch {
  key: string;
  hex: string;
  poeticName: string;
  enName: string;
  description: string;
  count: number;
  ratio: number;
  samplePhotos: StoryPhotoCard[];
}

export interface StorySpectrumMetrics {
  analyzedCount: number;
  avgBrightness: number;
  avgSaturation: number;
  dominantMood: string;
  moodTitle: string;
  moodSubtitle: string;
  moodDistribution: MoodDistributionItem[];
  palette: PaletteSwatch[];
}

export interface SubjectTagStat {
  name: string;
  count: number;
  ratio: number;
  coverPhoto?: StoryPhotoCard | null;
}

export interface StorySubjectsMetrics {
  headline: string;
  subheadline: string;
  topTags: SubjectTagStat[];
  moonCount: number;
  petCount: number;
  foodCount: number;
  portraitCount: number;
  landscapeCount: number;
}

export interface StoryCityItem {
  city: string;
  province: string;
  photoCount: number;
  activeDays: number;
  lat?: number | null;
  lng?: number | null;
  coverUrl?: string | null;
}

export interface StoryFootprintsMetrics {
  countryCount: number;
  provinceCount: number;
  cityCount: number;
  districtCount: number;
  sceneCount: number;
  homeCity?: string | null;
  homeCityLat?: number | null;
  homeCityLng?: number | null;
  topCities: StoryCityItem[];
  mapPoints: Array<{
    lng: number;
    lat: number;
    name: string;
    count: number;
    coverUrl?: string | null;
  }>;
  farthestCity?: string | null;
  farthestProvince?: string | null;
  farthestDistanceKm: number;
  farthestFirstVisitDate?: string | null;
  farthestPhotos: StoryPhotoCard[];
  photoTrajectoryKm: number;
}

export interface CommemorativeTicketItem {
  id: string;
  ticketType: 'train' | 'flight' | string;
  code: string;
  fromName: string;
  toName: string;
  dateTime: string;
  dateLabel: string;
  timeLabel: string;
  seatOrClass: string;
  mileageKm: number;
  durationMin: number;
  price: number;
  passenger: string;
  badge: string;
}

export interface StoryJourneyMetrics {
  hasTickets: boolean;
  trainCount: number;
  trainMileageKm: number;
  trainDurationMin: number;
  trainAmount: number;
  flightCount: number;
  flightMileageKm: number;
  flightDurationMin: number;
  flightAmount: number;
  totalTrips: number;
  totalMileageKm: number;
  totalHours: number;
  totalAmount: number;
  earthCircles: number;
  moonProgressPct: number;
  stationOrAirportCount: number;
  favoriteTrainPrefix?: string | null;
  workdayTrips: number;
  weekendTrips: number;
  topRoutes: RouteStats[];
  monthlyTrips: MonthlyFrequency[];
  featuredTickets: CommemorativeTicketItem[];
}

export interface AvatarFaceCrop {
  photoId: string;
  faceRect?: number[] | null;
}

export interface CompanionItem {
  name: string;
  photoCount: number;
  activeDays: number;
  citiesTogether: string[];
  firstTogetherDate?: string | null;
  lastTogetherDate?: string | null;
  avatarFace?: AvatarFaceCrop | null;
  samplePhotos: StoryPhotoCard[];
}

export interface StoryCompanionsMetrics {
  namedPeopleCount: number;
  totalFacePhotos: number;
  topCompanions: CompanionItem[];
}

export interface StoryMemoryCard {
  id: string;
  title: string;
  story?: string | null;
  dateRange: string;
  photoCount: number;
  coverUrl?: string | null;
}

export interface DiarySnippet {
  day: string;
  caption: string;
  photoCount: number;
}

export interface ChapterSnippet {
  title: string;
  period: string;
  summary?: string | null;
}

export interface StoryHighlightsMetrics {
  busiestDay?: string | null;
  busiestDayCount: number;
  busiestDayCity?: string | null;
  busiestDayCaption?: string | null;
  busiestDayPhotos: StoryPhotoCard[];
  memoriesCount: number;
  featuredMemories: StoryMemoryCard[];
  dailyFramesCount: number;
  diaryCaptions: DiarySnippet[];
  activeChapters: ChapterSnippet[];
}

export interface CameraGearItem {
  make: string;
  model: string;
  label: string;
  count: number;
  ratio: number;
}

export interface FocalBucketItem {
  key: string;
  label: string;
  rangeDesc: string;
  count: number;
  ratio: number;
}

export interface StoryCraftMetrics {
  cameraCount: number;
  topCameras: CameraGearItem[];
  focalBuckets: FocalBucketItem[];
  favoriteFocalLabel?: string | null;
  masterpieces: StoryPhotoCard[];
  quoteOfTheYear?: string | null;
  quotePhoto?: StoryPhotoCard | null;
}

export interface PersonaBadge {
  label: string;
  detail: string;
}

export interface StoryPersonaMetrics {
  title: string;
  archetypeCode: string;
  rarity: string;
  summary: string;
  keywords: string[];
  badges: PersonaBadge[];
  posterPhotos: StoryPhotoCard[];
}

export interface TrajectoryStopItem {
  index: number;
  month: number;
  monthLabel: string;
  dateRangeLabel: string;
  city: string;
  province: string;
  district: string;
  lat: number;
  lng: number;
  photoCount: number;
  curatedCount: number;
  isHomeBase: boolean;
  isFirstDiscovery: boolean;
  legDistanceKm: number;
  cumulativeDistanceKm: number;
  semanticTheme: string;
  vectorConfidence: number;
  storyNote: string;
  heroPhoto?: StoryPhotoCard | null;
  photos: StoryPhotoCard[];
}

export interface TrajectoryMonthChapter {
  month: number;
  monthLabel: string;
  hasJourney: boolean;
  rawCount: number;
  curatedCount: number;
  filteredOutCount: number;
  cities: string[];
  headline: string;
  semanticTheme: string;
  firstStopIndex?: number | null;
  coverPhoto?: StoryPhotoCard | null;
  photos: StoryPhotoCard[];
}

export interface VectorThemeLensItem {
  key: string;
  label: string;
  subtitle: string;
  matchCount: number;
  avgVectorScore: number;
  cities: string[];
  photos: StoryPhotoCard[];
}

export interface StoryTrajectoryMetrics {
  totalRawAssets: number;
  filteredScreenshotsAndClutter: number;
  curatedHighValueCount: number;
  vectorDimension: number;
  vectorModel: string;
  activeMonthsCount: number;
  totalStopsCount: number;
  trajectoryDistanceKm: number;
  stops: TrajectoryStopItem[];
  months: TrajectoryMonthChapter[];
  vectorLenses: VectorThemeLensItem[];
}

export interface AnnualVectorSearchResponse {
  year: number;
  query: string;
  mode: string;
  matchedTheme?: string | null;
  totalCuratedPool: number;
  results: StoryPhotoCard[];
}

export interface AnnualStoryReport {
  year: number;
  reportSerial: string;
  generatedAt: string;
  hasAnyPhotos: boolean;
  user: StoryUserProfile;
  overview: StoryOverviewMetrics;
  bookends: StoryBookendsMetrics;
  rhythm: StoryRhythmMetrics;
  circadian: StoryCircadianMetrics;
  seasons: StorySeasonsMetrics;
  spectrum: StorySpectrumMetrics;
  subjects: StorySubjectsMetrics;
  footprints: StoryFootprintsMetrics;
  trajectory: StoryTrajectoryMetrics;
  journey: StoryJourneyMetrics;
  companions: StoryCompanionsMetrics;
  highlights: StoryHighlightsMetrics;
  craft: StoryCraftMetrics;
  persona: StoryPersonaMetrics;
}
