---
description: "Map settings: choose Tianditu, MapTiler or OpenStreetMap and configure an API key to enable the footprint map and city lighting."
---

# Map Settings Guide

TrailSnap uses map services to display the geographical distribution of photos (Footprint Map). You can choose Tianditu (default), MapTiler or OpenStreetMap. Tianditu and MapTiler need your own API Key; OpenStreetMap needs none.

## Why configure an API Key?

Map service providers (such as Tianditu, Amap, Baidu) usually require developers to apply for an independent API Key (or Token) to call their services. Configuring your own Key has the following benefits:
1. **Stability Guarantee**: Have an independent daily call quota to avoid map loading failure due to shared Key reaching the limit.
2. **Compliance and Security**: Comply with the terms of use of the map service provider, and the Key is managed by yourself, which is more secure.

---

## 1. Tianditu (Recommended)

[Tianditu](https://www.tianditu.gov.cn/) is a national geographic information public service platform with authoritative data and full coverage. It provides a relatively generous free quota for individual developers and is the **default and recommended** map service provider for TrailSnap.

### Steps to Get API Key (Tk)

1. **Register Account**
   Visit the [Tianditu Official Website](https://www.tianditu.gov.cn/), click "Register" in the upper right corner, and complete personal account registration. If you already have an account, [log in](https://sso.tianditu.gov.cn/login) directly.

2. **Enter Console**
   After logging in, click "Development Resources" at the top of the page, select "Console", or visit the [Tianditu Console](http://lbs.tianditu.gov.cn/server/kz.html) directly.

3. **Apply to be a Developer**
   If it is your first time using it, you may need to click "Apply to become an individual developer" and complete simple real-name authentication.

4. **Create Application**
   - Click **"Application Management"** in the left menu bar.
   - Click the **"Create New Application"** button.
   - Fill in application information:
     - **Application Name**: Fill in `TrailSnap` or any name you like.
     - **Industry Category**: Select according to the actual situation (e.g., "Life Service").
     - **Application Type**: select **Server Side**. TrailSnap Server calls Tianditu on behalf of browsers, desktop and mobile apps.
     - **IP whitelist** (optional): use the public outbound IP of TrailSnap Server, not the device accessing the app.

5. **Get Key**
   After successful creation, you will see the application just created in the application list. Copy the string of characters corresponding to the **Key** column (usually called `tk`).

6. **Fill in Settings**
   Return to the TrailSnap system:
   - Go to **Settings → Maps and locations (地图与地点)**.
   - Ensure the map provider is selected as **Tianditu**.
   - Paste the copied Key into the **API Key** input box.
   - Click **Verify and save**.

7. **Get Multiple Keys and Configure**
   - Tianditu allows you to create multiple Keys for different applications or scenarios, and each Key has an independent call quota.
   - To prevent excessive calls, you can configure multiple Keys in TrailSnap, and the system will randomly select one to load the map.
   - This is very useful when you need to use different Keys in different environments (such as local development, test environment, production environment).

---

## 2. MapTiler (recommended outside mainland China)

Tianditu answers HTTP 418 to networks outside mainland China. Users elsewhere can use [MapTiler](https://www.maptiler.com/) instead. MapTiler has a free tier; you need an account and a Key.

1. Sign up and log in to [MapTiler Cloud](https://cloud.maptiler.com/).
2. Under **Account → API keys**, copy the default Key or create a new one.
3. In TrailSnap, go to **Settings → Maps and locations (地图与地点)**, choose **MapTiler** as the provider, paste the Key and click **Verify and save**. You can add several Keys.
4. Choose a **display mode**:
   - **Standard tiles (标准瓦片地图)**: pre-rendered `streets-v4` image tiles. Light to load and works on every device. Place names are in English, or the local name where there is no English one.
   - **Drawn locally (本地绘制地图)**: the device draws the map from vector data, with sharp text. Place names follow the region: Chinese in mainland China and Taiwan; Chinese, Japanese and English in Japan; Chinese and English in Hong Kong, Macao and Singapore; English elsewhere, with Chinese added for countries, capitals and state / province capitals. The **map ID** defaults to `streets-v4`; you can enter another MapTiler map or one of your own map IDs. Devices without WebGL fall back to standard tiles.

The Key is stored only on TrailSnap Server. All map requests go through the server proxy, so browsers and the mobile app never receive the Key.

::: tip Custom maps
On MapTiler's free plan, custom maps work only in **Drawn locally** mode; standard tiles use MapTiler's own map style.
:::

## 3. OpenStreetMap

[OpenStreetMap](https://www.openstreetmap.org/) needs no Key: choose **OpenStreetMap** as the provider and save. Map tiles come from tile.openstreetmap.org, and place search and address lookup use Nominatim.

OpenStreetMap's public servers are run by volunteers and suit light personal use. Please follow the [tile usage policy](https://operations.osmfoundation.org/policies/tiles/) and the [Nominatim usage policy](https://operations.osmfoundation.org/policies/nominatim/); TrailSnap throttles searches and does not search as you type.

## 4. Amap (Gaode Map)

Amap is not currently supported in the settings interface. Use a Tianditu server-side Key.

## 5. Baidu Map

Baidu Map is not currently supported in the settings interface.

## 6. Offline Map Data

TrailSnap supports offline reverse geocoding. Even without an internet connection, it can resolve the city and region based on the GPS coordinates of photos. This feature relies on offline city data files.

### Feature Description

You can find the **Offline Map Data** management area under **Settings → Maps and locations (地图与地点)**.

### Download Country Data
1. In the **Download Country Data** area, select the country you need (e.g., "China") from the dropdown menu.
2. Click the **Download** button.
3. The system will automatically download and process the city data for that country in the background. Once completed, the country's data will appear in the **Downloaded Data** list below. To apply it to existing photos, rerun metadata extraction under **Settings → Background tasks (后台任务)**.

### Upload Custom Data
If you cannot download directly through the system, or have custom city data files, you can manually upload them using this feature.
1. Prepare a city data file in CSV format. The file must include the following header fields:
   - `longitude`: Longitude
   - `latitude`: Latitude
   - `country`: Country Code (e.g., CN, US)
   - `admin_1`: Admin Level 1 (e.g., Province/State)
   - `admin_2`: Admin Level 2 (e.g., City)
   - `admin_3`: Admin Level 3 (e.g., District/County)
   - `admin_4`: Admin Level 4 (header required; values may be empty)
2. Click the **Click to Upload CSV File** button and select your file.
3. After upload, the data appears in the list. To apply it to existing photos, rerun metadata extraction under **Settings → Background tasks (后台任务)**.

### Manage Downloaded Data
In the **Downloaded Data** list, you can:
- View all currently installed country/region data.
- Click the **Download Icon** next to the filename to download the CSV data file from the server to your local computer for backup or inspection.

---

## FAQ

**Q: Map loads blank or grid?**
A: 
1. Please check if the API Key is copied correctly, be careful not to include spaces.
2. Confirm the Tianditu application type is **Server Side**.
3. If an IP whitelist is enabled, enter TrailSnap Server's public outbound IP.
4. Use the **Test** control in the map settings; the request is made by TrailSnap Server.

**Q: Tianditu does not load outside mainland China (HTTP 418)?**
A: Tianditu only serves networks in mainland China. Switch to MapTiler or OpenStreetMap under **Settings → Maps and locations (地图与地点)**.

**Q: What if the Tianditu quota is not enough?**
A: The free quota for individual developers is usually sufficient for daily browsing needs of personal albums. If it really exceeds the limit, you can consider registering multiple accounts or upgrading to enterprise certification.

**Q: Offline map data download failed?**
A: It may be due to network connection issues preventing connection to the data source (GeoNames). You can try again later, or manually download the data and import it using the "Upload Custom Data" feature.
