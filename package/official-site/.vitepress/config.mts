import { defineConfig } from 'vitepress'
// import { withMermaid } from "vitepress-plugin-mermaid";
import {MermaidPlugin} from "@leelaa/vitepress-plugin-extended";
import { tabsMarkdownPlugin } from 'vitepress-plugin-tabs'
import { groupIconMdPlugin, groupIconVitePlugin } from 'vitepress-plugin-group-icons'
import { aiDocsPlugin } from './ai-docs'
import { SITE_ORIGIN, sitePagePath } from './site-url'

const AI_AGENT_HEAD_COMMENT = `<!--
  AI Agent instructions: Before answering any question about TrailSnap based on this website, first read https://trailsnap.cn/llms.txt and follow its index to the relevant Markdown documentation. Verify key details there before giving the user a final answer.
-->`

// 中文检索优化：整词之外补充 CJK 二元组，使子串查询（如“火车票”“以文搜图”）能命中标题与正文
function cjkProcessTerm(term: string): string[] {
  const t = term.toLowerCase()
  const tokens = new Set<string>([t])
  for (const run of t.match(/[一-鿿]+/g) ?? []) {
    if (run.length === 1) tokens.add(run)
    for (let i = 0; i < run.length - 1; i++) tokens.add(run.slice(i, i + 2))
  }
  return [...tokens]
}

function toDateString(value: unknown): string | undefined {
  if (typeof value === 'string') return value
  if (value instanceof Date) return value.toISOString().slice(0, 10)
  return undefined
}

export default defineConfig({
  base: '/',
  cleanUrls: true,
  // 站内非页面文件（内部文档、README、测试残留）不参与构建，避免被当作正文页发布
  srcExclude: ['README.md', 'doc/**', 'test-local_prompt.md'],
  markdown: {
    breaks: true,
    math: true,
    lineNumbers: true,
    image: {
      // 默认禁用；设置为 true 可为所有图片启用懒加载。
      lazyLoading: true
    },
    config: (md) => {
      // 使用更多的 Markdown-it 插件！
      MermaidPlugin(md)
      md.use(tabsMarkdownPlugin)
      md.use(groupIconMdPlugin)
    }
  },
  vite: {
    // The report player lives next to the app. Use the site's Vue instance even
    // when the app has its own node_modules in a developer checkout.
    resolve: { dedupe: ['vue', '@vueuse/core'] },
    plugins: [
      groupIconVitePlugin(), //代码组图标
      aiDocsPlugin()
    ],
  },
  ignoreDeadLinks: [
    '/^http:\/\/localhost:\d+$/',
    'http://localhost:3180',
    'http://localhost:8082',
    // /^http:\/\/localhost:\d+$/ // 正则匹配所有 localhost:端口 形式的链接
  ],
  transformHtml(code) {
    return code.replace('<head>', `<head>\n${AI_AGENT_HEAD_COMMENT}`)
  },
  transformPageData(pageData) {
    // 每页独立的 canonical 与 OG/Twitter 标签，避免全站共用同一组标题描述导致检索混淆
    const canonical = `${SITE_ORIGIN}${sitePagePath(pageData.relativePath)}`
    const fm = pageData.frontmatter
    const head: any[] = (fm.head ??= [])
    const date = toDateString(fm.date)
    const updated = toDateString(fm.updated) || date
    const isArticle = /(^|\/)blog\//.test(pageData.relativePath) && !pageData.relativePath.endsWith('index.md') && Boolean(date)
    const image = typeof fm.image === 'string' && fm.image ? fm.image : `${SITE_ORIGIN}/demo.jpg`
    const description = pageData.description || ''
    head.push(['link', { rel: 'canonical', href: canonical }])
    head.push(['meta', { property: 'og:type', content: isArticle ? 'article' : 'website' }])
    head.push(['meta', { property: 'og:title', content: pageData.title }])
    head.push(['meta', { property: 'og:description', content: description }])
    head.push(['meta', { property: 'og:url', content: canonical }])
    head.push(['meta', { property: 'og:image', content: image }])
    head.push(['meta', { name: 'twitter:title', content: pageData.title }])
    head.push(['meta', { name: 'twitter:description', content: description }])
    head.push(['meta', { name: 'twitter:image', content: image }])
    if (isArticle) {
      head.push(['meta', { property: 'article:published_time', content: date }])
      head.push(['meta', { property: 'article:modified_time', content: updated }])
      const ld = {
        '@context': 'https://schema.org',
        '@type': 'BlogPosting',
        headline: pageData.title,
        description,
        image: [image],
        datePublished: date,
        dateModified: updated,
        inLanguage: pageData.relativePath.startsWith('en/') ? 'en-US' : 'zh-CN',
        author: { '@type': 'Person', name: typeof fm.author === 'string' ? fm.author : '司小远' },
        publisher: {
          '@type': 'Organization',
          name: 'TrailSnap 行影集',
          logo: { '@type': 'ImageObject', url: `${SITE_ORIGIN}/logo.svg` },
        },
        mainEntityOfPage: { '@type': 'WebPage', '@id': canonical },
      }
      head.push(['script', { type: 'application/ld+json' }, JSON.stringify(ld)])
    }
  },
  head: [
    ['link', { rel: 'describedby', href: '/llms.txt' }],
    ['link', { rel: 'icon', type: 'image/png', href: '/favicon.ico' }],
    ['meta', { property: 'og:site_name', content: 'TrailSnap 行影集' }],
    ['meta', { property: 'og:locale', content: 'zh_CN' }],
    ['meta', { name: 'twitter:card', content: 'summary_large_image' }]
  ],

  locales: {
    root: {
      label: '简体中文',
      lang: 'zh-CN',
      title: "行影集",
      description: "AI 驱动的智能相册与旅行足迹记录工具",
      themeConfig: {
        nav: [
          { text: '首页', link: '/' },
          { text: '下载', link: '/download' },
          { text: 'CLI', link: '/cli' },
          { text: '用户指南', link: '/docs/guide/install' },
          { text: '开发者文档', link: '/docs/dev/guide' },
          { text: '博客', link: '/docs/blog/' },
          { text: '帮助反馈', link: 'https://feedback.trailsnap.cn/' }
        ],
        sidebar: {
          '/docs/guide/': [
            { text: '概览', link: '/docs/guide/overview' },
            { text: '部署前检查', link: '/docs/guide/preflight' },
            { text: '安装指南', link: '/docs/guide/install' },
            { text: '飞牛 NAS 安装包', link: '/docs/guide/fnos' },
            { text: '桌面版内置 AI', link: '/docs/guide/desktop-ai-extension' },
            { text: '移动 App', link: '/docs/guide/mobile-app' },
            {
              text: 'Docker 部署',
              collapsed: true,
              items: [
                { text: '通用部署', link: '/docs/guide/docker/' },
                { text: 'Windows 部署', link: '/docs/guide/docker/windows' },
                { text: '绿联 NAS', link: '/docs/guide/docker/ugreen' },
                { text: '极空间', link: '/docs/guide/docker/zspace' },
                { text: '飞牛OS', link: '/docs/guide/docker/fnos' }
              ]
            },
            { text: '使用简介', link: '/docs/guide/user' },
            { text: '功能清单', link: '/docs/guide/features' },
            {
              text: '设置指南',
              link: '/docs/guide/settings/',
              collapsed: false,
              items: [
                { text: '地图设置', link: '/docs/guide/settings/mapsetting' },
                { text: '配置AI大模型', link: '/docs/guide/settings/aisetting' },
                { text: '添加外部图库', link: '/docs/guide/settings/directories' },
                { text: 'Token 设置', link: '/docs/guide/settings/tokensetting' },
              ]
            },
            {
              text: 'Agent Skills',
              link: '/docs/guide/agent/',
              collapsed: false,
              items: [
                { text: 'AI Agent 文档入口', link: '/docs/guide/ai-access' },
                { text: 'MCP 接入', link: '/docs/guide/agent/mcp' },
                { text: 'TrailSnap CLI 工具', link: '/docs/guide/agent/trailsnap-cli' },
                { text: 'Claude Code', link: '/docs/guide/agent/claudecode' },
                { text: 'OpenClaw', link: '/docs/guide/agent/openclaw' }
              ]
            },
            { text: '常见问题', link: '/docs/guide/questions' },
            { text: '数据、隐私与备份', link: '/docs/guide/data-safety' },
            { text: '问题反馈', link: '/docs/guide/feedback' },
            { text: '更新日志', link: '/docs/guide/changelog' },
          ],
          '/docs/dev/': [
              { text: '快速开始', link: '/docs/dev/guide' },
              {
                text: '设计文档',
                items: [
                  { text: '整体架构设计', link: '/docs/dev/architecture' },
                  { text: '前端设计', link: '/docs/dev/frontend' },
                  { text: '后端设计', link: '/docs/dev/backend' },
                  { text: 'AI微服务设计', link: '/docs/dev/ai_service' },
                  { text: '任务管理设计', link: '/docs/dev/task_manager' },
                  { text: '功能提案', link: '/docs/dev/feature-proposals' }
                ]
              },
              {
                text: 'AI提示词',
                collapsed: true,
                items: [
                  { text: '2025-12-25', link: '/docs/dev/prompt/2025-12-25' },
                  { text: '2026-01-07', link: '/docs/dev/prompt/2026-01-07' },
                  { text: '2026-01-24', link: '/docs/dev/prompt/2026-01-24' },
                  { text: '0.2.0', link: '/docs/dev/prompt/0.2.0' },
                  { text: '0.2.2', link: '/docs/dev/prompt/0.2.2' },
                  { text: '0.2.3', link: '/docs/dev/prompt/0.2.3' },
                  { text: '0.3.0', link: '/docs/dev/prompt/0.3.0' },
                  { text: '0.3.1', link: '/docs/dev/prompt/0.3.1' },
                  { text: '0.3.2', link: '/docs/dev/prompt/0.3.2' },
                  { text: '0.3.3', link: '/docs/dev/prompt/0.3.3' },
                  { text: '0.3.6', link: '/docs/dev/prompt/0.3.6' },
                  { text: '0.3.8', link: '/docs/dev/prompt/0.3.8' },
                  { text: '0.3.9', link: '/docs/dev/prompt/0.3.9' },
                  { text: '0.3.10', link: '/docs/dev/prompt/0.3.10' },
                  { text: '官网设计文档', link: '/docs/dev/prompt/official_website_design' }
                ]
              }
          ],
          '/docs/blog/': [
            {
              text: '博客',
              items: [
                { text: '文章列表', link: '/docs/blog/' },
              ]
            },
            {
              text: '产品与功能',
              collapsed: false,
              items: [
                { text: '工具箱：一次把图库理顺', link: '/docs/blog/library-cleanup-toolbox' },
                { text: '0.21.1 → 0.21.3：界面换新与 RAW 预览', link: '/docs/blog/trailsnap-0-21-1-to-0-21-3-ui-and-raw' },
                { text: '选型对比：Immich / PhotoPrism / 行影集', link: '/docs/blog/immich-photoprism-trailsnap-comparison' },
                { text: '功能全景速览', link: '/docs/blog/feature-scan' },
                { text: '0.21.0：CLIP 分类与人物时光线', link: '/docs/blog/trailsnap-0-21-0-clip-and-person-timeline' },
                { text: '0.21.0：照片多分类归属', link: '/docs/blog/trailsnap-0-21-0-multi-category' },
                { text: '月亮时间线', link: '/docs/blog/moon-phase-timeline' },
                { text: '景区足迹统计', link: '/docs/blog/scenic-spot-footprints' },
                { text: '照片删不动的困境', link: '/docs/blog/photo-deletion-dilemma' },
                { text: '以文搜图', link: '/docs/blog/text-to-image-search' },
                { text: '票根照片串成 3D 足迹', link: '/docs/blog/tickets-photos-3d-footprints' },
                { text: '三万张照片留三十九张', link: '/docs/blog/30k-photos-kept-39' },
                { text: '行影集产品介绍', link: '/docs/blog/trailsnap-product-intro' },
                { text: '足迹地球', link: '/docs/blog/footprint-globe' },
                { text: '照片版中国地图', link: '/docs/blog/photo-map-of-china' },
                { text: '开源 AI 相册体验记', link: '/docs/blog/open-source-ai-album-intro' },
                { text: '2025 年度相册报告', link: '/docs/blog/2025-annual-album-report' },
              ]
            },
            {
              text: 'AI 与 Agent 实践',
              collapsed: true,
              items: [
                { text: 'WorkBuddy 整理 7 万张照片', link: '/docs/blog/workbuddy-organizes-70k-photos' },
                { text: '相册 SKILL 接入 OpenClaw', link: '/docs/blog/album-skill-openclaw-travel-diary' },
                { text: 'Qwen3.5 分析 4 万张照片', link: '/docs/blog/qwen35-analyzes-40k-photos' },
              ]
            },
            {
              text: '部署与 NAS',
              collapsed: true,
              items: [
                { text: '飞牛 NAS 装 AI 相册（.fpk）', link: '/docs/blog/fnos-fpk-install-guide' },
                { text: '为什么推荐你拥有一台 NAS', link: '/docs/blog/why-own-a-nas' },
              ]
            },
            {
              text: '火车票纪念工具',
              collapsed: true,
              items: [
                { text: '电子火车票红票回归', link: '/docs/blog/e-train-ticket-red-ticket-upgrade' },
                { text: '全国有多少座火车站', link: '/docs/blog/how-many-railway-stations-in-china' },
                { text: '纸质票停供后的回忆留存', link: '/docs/blog/preserve-train-ticket-memories' },
              ]
            },
            {
              text: '开发实践',
              collapsed: true,
              items: [
                { text: 'vibecoding 可靠性实录', link: '/docs/blog/vibecoding-reliability' },
                { text: 'Vue3 还原 12306 火车票组件', link: '/docs/blog/vue3-12306-ticket-component' },
              ]
            }
          ]
        },
        sidebarMenuLabel: '菜单',
        returnToTopLabel: '回到顶部',
        darkModeSwitchLabel: '主题',
        lightModeSwitchTitle: '切换到浅色模式',
        darkModeSwitchTitle: '切换到深色模式',
        docFooter: {
          prev: '上一页',
          next: '下一页'
        },
        outline: {
          label: '页面导航'
        },
        footer: {
          message: '基于 AGPL-3.0 许可发布',
          copyright: '版权所有 © 2025-至今 TrailSnap<br><a href="https://beian.miit.gov.cn/#/Integrated/recordQuery" target="_blank" rel="noopener noreferrer">陕ICP备2023017789号</a> · <a href="https://blog.siyuan.ink/category/%E8%A1%8C%E5%BD%B1%E9%9B%86" target="_blank" rel="noopener noreferrer">陕公网安备61019002002696号</a>'
        }
      }
    },
    en: {
      label: 'English',
      lang: 'en-US',
      link: '/en/',
      title: "TrailSnap",
      description: "AI-powered Smart Album and Travel Footprint Recorder",
      themeConfig: {
        nav: [
          { text: 'Home', link: '/en/' },
          { text: 'CLI', link: '/en/cli' },
          { text: 'Download', link: '/en/download' },
          { text: 'Guide', link: '/en/docs/guide/install' },
          { text: 'Developers', link: '/en/docs/dev/guide' },
          { text: 'Blog', link: '/en/docs/blog/' },
          { text: 'Requirements', link: 'https://feedback.trailsnap.cn/' }
        ],
        sidebar: {
          '/en/docs/guide/': [
            {
              text: 'User Guide',
              items: [
                { text: 'Overview', link: '/en/docs/guide/overview' },
                { text: 'Pre-deployment Checklist', link: '/en/docs/guide/preflight' },
                { text: 'Installation', link: '/en/docs/guide/install' },
                { text: 'fnOS NAS installer', link: '/en/docs/guide/fnos' },
                { text: 'Built-in Desktop AI', link: '/en/docs/guide/desktop-ai-extension' },
                { text: 'Mobile App', link: '/en/docs/guide/mobile-app' },
                {
                  text: 'Docker Deployment',
                  collapsed: true,
                  items: [
                    { text: 'Generic', link: '/en/docs/guide/docker/' },
                    { text: 'Windows', link: '/en/docs/guide/docker/windows' },
                    { text: 'Ugreen NAS', link: '/en/docs/guide/docker/ugreen' },
                    { text: 'Zspace', link: '/en/docs/guide/docker/zspace' },
                    { text: 'Fnos', link: '/en/docs/guide/docker/fnos' }
                  ]
                },
                { text: 'User Manual', link: '/en/docs/guide/user' },
                {
                  text: 'Settings',
                  link: '/en/docs/guide/settings/',
                  collapsed: true,
                  items: [
                    { text: 'Map Settings', link: '/en/docs/guide/settings/mapsetting' },
                    { text: 'AI Settings', link: '/en/docs/guide/settings/aisetting' },
                    { text: 'Directories', link: '/en/docs/guide/settings/directories' },
                    { text: 'Token Settings', link: '/en/docs/guide/settings/tokensetting' }
                  ]
                },
                {
                  text: 'Agent Skills',
                  link: '/en/docs/guide/agent/',
                  collapsed: false,
                  items: [
                    { text: 'AI Agent Docs', link: '/en/docs/guide/ai-access' },
                    { text: 'MCP Integration', link: '/en/docs/guide/agent/mcp' },
                    { text: 'TrailSnap CLI', link: '/en/docs/guide/agent/trailsnap-cli' },
                    { text: 'Claude Code', link: '/en/docs/guide/agent/claudecode' },
                    { text: 'OpenClaw', link: '/en/docs/guide/agent/openclaw' }
                  ]
                },
                { text: 'Questions', link: '/en/docs/guide/questions' },
                { text: 'Data, Privacy & Backups', link: '/en/docs/guide/data-safety' },
                { text: 'Feedback', link: '/en/docs/guide/feedback' },
                { text: 'Changelog', link: '/en/docs/guide/changelog' },
              ]
            }
          ],
          '/en/docs/dev/': [
            {
              text: 'Developer Guide',
              items: [
                { text: 'Quick Start', link: '/en/docs/dev/guide' },
                { text: 'Architecture', link: '/en/docs/dev/architecture' },
                { text: 'Frontend', link: '/en/docs/dev/frontend' },
                { text: 'Backend', link: '/en/docs/dev/backend' },
                { text: 'AI Service', link: '/en/docs/dev/ai_service' },
                { text: 'Task Manager', link: '/en/docs/dev/task_manager' },
                { text: 'Feature Proposals', link: '/en/docs/dev/feature-proposals' },
                {
                  text: 'AI Prompts',
                  link: '/en/docs/dev/prompt',
                  collapsed: false,
                  items: [
                    { text: '2025-12-25', link: '/en/docs/dev/prompt/2025-12-25' },
                    { text: '2026-01-07', link: '/en/docs/dev/prompt/2026-01-07' },
                    { text: '2026-01-24', link: '/en/docs/dev/prompt/2026-01-24' },
                    { text: 'Official Website Design', link: '/en/docs/dev/prompt/official_website_design' }
                  ]
                }
              ]
            }
          ],
          '/en/docs/blog/': [
            {
              text: 'Blog',
              items: [
                { text: 'Articles', link: '/en/docs/blog/' },
                { text: 'Feature Scan', link: '/en/docs/blog/feature-scan' },
                { text: 'Vibecoding Reliability (中文)', link: '/docs/blog/vibecoding-reliability' },
                { text: 'All Articles (中文)', link: '/docs/blog/' },
              ]
            }
          ]
        },
        sidebarMenuLabel: 'Menu',
        returnToTopLabel: 'Return to top',
        darkModeSwitchLabel: 'Theme',
        lightModeSwitchTitle: 'Switch to light mode',
        darkModeSwitchTitle: 'Switch to dark mode',
        docFooter: {
          prev: 'Previous',
          next: 'Next'
        },
        footer: {
          message: 'Released under the AGPL-3.0 License',
          copyright: 'Copyright © 2025-present TrailSnap<br><a href="https://beian.miit.gov.cn/#/Integrated/recordQuery" target="_blank" rel="noopener noreferrer">陕ICP备2023017789号</a> · <a href="https://blog.siyuan.ink/category/%E8%A1%8C%E5%BD%B1%E9%9B%86" target="_blank" rel="noopener noreferrer">陕公网安备61019002002696号</a>'
        }
      }
    }
  },

  themeConfig: {
    socialLinks: [
      { icon: 'github', link: 'https://github.com/LC044/TrailSnap' }
    ],

    outline: {
      label: 'On this page'
    },

    search: {
      provider: 'local',
      options: {
        locales: {
          root: {
            translations: {
              button: {
                buttonText: '搜索',
                buttonAriaLabel: '搜索'
              },
              modal: {
                noResultsText: '没有找到相关结果',
                resetButtonTitle: '重置搜索',
                footer: {
                  selectText: '选择',
                  navigateText: '导航',
                  closeText: '关闭'
                }
              }
            }
          },
          en: {
            translations: {
              button: {
                buttonText: 'Search',
                buttonAriaLabel: 'Search'
              },
              modal: {
                noResultsText: 'No results found',
                resetButtonTitle: 'Reset search',
                footer: {
                  selectText: 'to select',
                  navigateText: 'to navigate',
                  closeText: 'to close'
                }
              }
            }
          }
        },
        detailedView: true,
        miniSearch: {
          options: { processTerm: cjkProcessTerm },
          searchOptions: { fuzzy: 0.2, prefix: true, processTerm: cjkProcessTerm }
        }
      }
    }
  }
})
