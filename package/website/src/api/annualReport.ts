import type { AnnualStoryData, AnnualStoryYears } from '@/types/annualStory';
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
    params: year ? { year } : undefined,
    silentError: true,
  })) as unknown as ApiEnvelope<AnnualStoryData>;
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