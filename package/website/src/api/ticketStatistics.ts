import request from "@/utils/request";
import type { StationListResponse } from "@/api/railway";

export interface MapFeature {
  type: "Feature";
  properties: {
    name?: string;
    fullname?: string;
    cp?: number[];
    center?: number[];
    centroid?: number[];
  };
  geometry: { type: string; coordinates: unknown };
}
export interface TicketMap {
  type: "FeatureCollection";
  features: MapFeature[];
}

let cachedStationsPromise: Promise<Map<string, string>> | null = null;
let cachedMapData: TicketMap | null = null;

export const ticketStatisticsApi = {
  async map(signal?: AbortSignal) {
    if (cachedMapData) return cachedMapData;
    const data = (
      await request.get<TicketMap>("/api/medias/geojson", {
        params: { level: "city" },
        signal,
        silentError: true,
      })
    ).data;
    if (data?.features?.length) {
      cachedMapData = data;
    }
    return data;
  },
  async stationCities() {
    const cities = new Map<string, string>();
    let count = 0;
    for (let page = 1; ; page++) {
      const data = (
        await request.get<StationListResponse>("/api/railway/stations", {
          params: { page, page_size: 2000 },
          silentError: true,
        })
      ).data;
      if (!data?.list?.length) break;
      for (const station of data.list)
        if (station.city) cities.set(station.station_name, station.city);
      count += data.list.length;
      if (count >= data.total) break;
    }
    return cities;
  },
  stationCitiesCached() {
    if (!cachedStationsPromise) {
      cachedStationsPromise = this.stationCities().catch((err) => {
        cachedStationsPromise = null;
        throw err;
      });
    }
    return cachedStationsPromise;
  },
};
