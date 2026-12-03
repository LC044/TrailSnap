# 首页静态资源说明

官网首页、下载页和 CLI 页（`.vitepress/theme/components/night/`）使用的静态资源都放在 `public/home/`。

| 路径 | 内容 | 来源 / 生成方式 |
| --- | --- | --- |
| `public/home/p/*.webp` | 首屏照片隧道、以文搜图、便当格使用的缩略图（长边 560px，WebP q70） | 原 `public/showcase/puzzle-photos`（公开演示站照片）及 Unsplash 风景图，已剔除人像与文档截图 |
| `public/home/d/*.webp` | 旅行游记与结尾大字使用的配图 | 由 `public/examples/images/*.jpg` 压缩生成，裁去相机水印 |
| `public/home/china-dots.json` | 足迹地图的点阵坐标、南海诸岛及九段线 | 由原 `public/showcase/province-geo.json` 按 0.62° 六边形网格采样生成（可在 git 历史中找到源文件） |
| `public/home/moon-classic.jpg` | 月迹卡片的月球贴图 | NASA/JPL/USGS，[PIA00405](https://images.nasa.gov/details/PIA00405) |
| `public/home/fonts/ts-display.woff2` | 标题字体子集 | Noto Serif SC（SIL Open Font License 1.1），由 `subset_font.py` 生成 |

## 修改首页文案后

标题字体只包含页面实际用到的字。修改 `night/` 组件中的文案后需重新生成：

```bash
pip install fonttools brotli
python scripts/home-assets/subset_font.py --font /path/to/NotoSerifSC-VF.ttf
```
