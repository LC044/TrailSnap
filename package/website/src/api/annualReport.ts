import type { AnnualStoryCompare, AnnualStoryData, AnnualStoryWallPayload, AnnualStoryYears, AnnualStoryTimeline } from '@/types/annualStory';
import type {
  UserInfo,
  TimeMetrics,
  MemoryMetrics,
  LocationMetrics,
  SeasonMetrics,
  EmotionMetrics,
  EasterEgg,
  ExpenseMetrics,
  TicketDetail,
  TravelBehaviorMetrics,
  ComprehensiveMetrics,
  TransportAnalysisMetrics,
} from '@/types/annualReport';
import type { Photo } from '@/types/album';
import request from '@/utils/request';

interface ApiEnvelope<T> {
  code: number;
  msg: string;
  data: T | null;
}

/** Years that can open the in-app annual album report (descending). */
export async function getAnnualStoryYears(): Promise<AnnualStoryYears> {
  // Response interceptor returns the raw `{ code, msg, data }` envelope when `code` is present.
  const res = (await request.get<ApiEnvelope<AnnualStoryYears>>(
    '/api/annual-report/story/years',
  )) as unknown as ApiEnvelope<AnnualStoryYears>;
  return res.data || { years: [], latestYear: null };
}

/** Complete annual story payload for the signed-in user. `year` defaults to latest. */
export async function getAnnualStory(year?: number): Promise<AnnualStoryData | null> {
  const res = (await request.get<ApiEnvelope<AnnualStoryData>>('/api/annual-report/story', {
    timeout: 120000, retry: false,
    params: year ? { year } : undefined,
    silentError: true,
  })) as unknown as ApiEnvelope<AnnualStoryData>;
  return res.data ?? null;
}

/** Fast entrance photo wall only; the rest of the report is fetched separately. */
export async function getAnnualStoryWall(year?: number): Promise<AnnualStoryWallPayload | null> {
  const res = (await request.get<ApiEnvelope<AnnualStoryWallPayload>>('/api/annual-report/story/wall', {
    retry: false,
    params: year ? { year } : undefined,
    silentError: true,
  })) as unknown as ApiEnvelope<AnnualStoryWallPayload>;
  return res.data ?? null;
}

/** This-year vs last-year aggregates for the Time Machine chapter. */
export async function getAnnualStoryCompare(year?: number): Promise<AnnualStoryCompare | null> {
  const res = (await request.get<ApiEnvelope<AnnualStoryCompare>>('/api/annual-report/story/compare', {
    timeout: 20000, retry: false,
    params: year ? { year } : undefined,
    silentError: true,
  })) as unknown as ApiEnvelope<AnnualStoryCompare>;
  return res.data ?? null;
}

/** Cross-year photo wall + timeline (per-year briefs and a Top-5 row each). */
export async function getAnnualStoryTimeline(year?: number): Promise<AnnualStoryTimeline | null> {
  const res = (await request.get<ApiEnvelope<AnnualStoryTimeline>>('/api/annual-report/story/timeline', {
    params: year ? { year } : undefined,
    timeout: 20000, retry: false,
    silentError: true,
  })) as unknown as ApiEnvelope<AnnualStoryTimeline>;
  return res.data ?? null;
}

/** Base64 thumbnail used to draw share posters without cross-origin canvas tainting. */
export async function getAnnualStoryPhotoBase64(
  ownerId: string,
  photoId: string,
  size: 'small' | 'medium' = 'medium',
): Promise<string | null> {
  try {
    // This endpoint returns a plain `{ base64 }` JSON body, so the interceptor keeps the
    // AxiosResponse wrapper (unlike BaseResponse endpoints). Accept both shapes.
    const res = (await request.get<{ base64?: string }>(
      `/api/medias/${ownerId}/${photoId}/thumbnail`,
      { params: { v: 'privacy', size, format: 'base64' }, silentError: true },
    )) as unknown as { base64?: string; data?: { base64?: string } };
    const b64 = res?.base64 ?? res?.data?.base64;
    return b64 ? `data:image/webp;base64,${b64}` : null;
  } catch {
    return null;
  }
}

/* ========================================================================== */
/* Legacy 2025 annual report (kept as a read-only historical report)          */
/* ========================================================================== */

export async function getReportExpenses(startTime: string, endTime: string): Promise<ExpenseMetrics> {
  const data = await request.get<ExpenseMetrics>('/api/annual-report/expenses', {
    params: {
      start_time: startTime,
      end_time: endTime,
    },
  });
  return data.data;
}

export async function getReportExpenseDetails(startTime: string, endTime: string): Promise<TicketDetail[]> {
  const retries = 2;
  let lastError;

  for (let i = 0; i <= retries; i++) {
    try {
      const data = await request.get<TicketDetail[]>('/api/annual-report/expenses/details', {
        params: {
          start_time: startTime,
          end_time: endTime,
        },
      });
      return data.data;
    } catch (error) {
      lastError = error;
      if (i < retries) {
        await new Promise((resolve) => setTimeout(resolve, 500));
        continue;
      }
    }
  }
  throw lastError;
}

export async function getReportSummary(startTime: string, endTime: string): Promise<{ user: UserInfo; time: TimeMetrics }> {
  const data = await request.get<{ user: UserInfo; time: TimeMetrics }>('/api/annual-report/summary', {
    params: {
      start_time: startTime,
      end_time: endTime,
    },
  });
  return data.data;
}

export async function getReportMemory(startTime: string, endTime: string): Promise<MemoryMetrics> {
  const data = await request.get<MemoryMetrics>('/api/annual-report/memory', {
    params: {
      start_time: startTime,
      end_time: endTime,
    },
  });
  return data.data;
}

export async function getReportLocation(startTime: string, endTime: string): Promise<LocationMetrics> {
  const data = await request.get<LocationMetrics>('/api/annual-report/location', {
    params: {
      start_time: startTime,
      end_time: endTime,
    },
  });
  return data.data;
}

export async function getReportSeason(startTime: string, endTime: string): Promise<SeasonMetrics> {
  const data = await request.get<SeasonMetrics>('/api/annual-report/season', {
    params: {
      start_time: startTime,
      end_time: endTime,
    },
  });
  return data.data;
}

export async function getReportEmotion(startTime: string, endTime: string): Promise<EmotionMetrics> {
  const data = await request.get<EmotionMetrics>('/api/annual-report/emotion', {
    params: {
      start_time: startTime,
      end_time: endTime,
    },
  });
  return data.data;
}

export async function getReportEasterEgg(startTime: string, endTime: string): Promise<EasterEgg> {
  const data = await request.get<EasterEgg>('/api/annual-report/easter-egg', {
    params: {
      start_time: startTime,
      end_time: endTime,
    },
  });
  return data.data;
}

export async function getReportTravelBehavior(startTime: string, endTime: string): Promise<TravelBehaviorMetrics> {
  const data = await request.get<TravelBehaviorMetrics>('/api/annual-report/travel-behavior', {
    params: {
      start_time: startTime,
      end_time: endTime,
    },
  });
  return data.data;
}

export async function getReportComprehensive(startTime: string, endTime: string): Promise<ComprehensiveMetrics> {
  const data = await request.get<ComprehensiveMetrics>('/api/annual-report/comprehensive', {
    params: {
      start_time: startTime,
      end_time: endTime,
    },
  });
  return data.data;
}

export async function getReportTransportAnalysis(startTime: string, endTime: string): Promise<TransportAnalysisMetrics> {
  const data = await request.get<TransportAnalysisMetrics>('/api/annual-report/transport-analysis', {
    params: {
      start_time: startTime,
      end_time: endTime,
    },
  });
  return data.data;
}

export async function getAnnualReportPhotos(startTime: string, endTime: string): Promise<Record<number, Photo[]>> {
  const { data } = await request.get<Record<number, Photo[]>>('/api/annual-report/photos', {
    params: {
      start_time: startTime,
      end_time: endTime,
    },
  });
  return data;
}

export async function checkReportAvailability(year: number): Promise<{ available: boolean; reason?: string }> {
  const data = await request.get<{ available: boolean; reason?: string }>('/api/annual-report/check', {
    params: { year },
  });
  return data.data;
}

export async function generateReport(year: number): Promise<{ success: boolean; message: string }> {
  const data = await request.post<{ success: boolean; message: string }>('/api/annual-report/generate', { year });
  return data.data;
}