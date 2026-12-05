import type { CapacitorConfig } from '@capacitor/cli'

const config: CapacitorConfig = {
  appId: 'cn.trailsnap.app',
  appName: '行影集',
  webDir: 'dist',
  backgroundColor: '#f8fafc',
  loggingBehavior: 'debug',
  server: {
    // The native app connects to user-hosted LAN servers that commonly use
    // plain HTTP. Keep the app shell on the same scheme so Android WebView
    // does not block media elements as mixed content.
    androidScheme: 'http',
  },
  android: {
    // Self-hosted instances are often exposed on a LAN over HTTP.
    allowMixedContent: true,
    // 遥控器按键不算「用户手势」，而实况照片/视频是进页面就自动播的。
    // WebView 默认要求手势才允许出声播放，这里放开，否则电视上一进播放器就是黑屏不动。
    // 网页侧仍然只在需要时调 <video>.play()：实况静音循环、普通视频按 OK 全屏后才播。
    mediaPlaybackRequiresUserGesture: false,
  },
  plugins: {
    // MainActivity handles insets consistently on all Android/WebView versions.
    SystemBars: { insetsHandling: 'disable' },
  },
}

export default config
