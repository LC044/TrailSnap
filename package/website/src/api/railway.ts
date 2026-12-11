import request from '@/utils/request';
import type { BaseResponse } from '@/types/railway';

export interface TicketItem {
  id?: string;
  train_code: string;
  departure_station: string;
  arrival_station: string;
  date_time?: string;
}

export interface TicketStats {
  id?: string;
  distance_km: number;
  duration_minutes: number;
  train_no?: string;
}

export interface Station {
  station_name: string;
  city: string;
  province: string;
  telecode?: string;
}

export interface StationListResponse {
  total: number;
  list: Station[];
}

const stationPageCache = new Map<string, Promise<StationListResponse>>();

export const railwayService = {
  /**
   * 批量计算车票里程和时长
   */
  async getBatchStats(items: TicketItem[]) {
    // request interceptor handles unwrapping of BaseResponse
    const data = await request.post<{data:TicketStats[],code:number,message:string}>('/api/railway/stats/batch', { items });
    return data.data
  },

  /**
   * 获取所有站点信息
   */
  async getStations(params?: { page?: number; page_size?: number; keyword?: string }) {
    if (!params?.keyword) {
      const key = `${params?.page ?? 1}:${params?.page_size ?? 50}`;
      let cached = stationPageCache.get(key);
      if (!cached) {
        cached = request
          .get<{data:StationListResponse,code:number,message:string}>('/api/railway/stations', { params })
          .then((data) => data.data as unknown as StationListResponse)
          .catch((err) => {
            stationPageCache.delete(key);
            throw err;
          });
        stationPageCache.set(key, cached);
      }
      return cached;
    }
    const data = await request.get<{data:StationListResponse,code:number,message:string}>('/api/railway/stations', { params });
    return data.data
  }
};
