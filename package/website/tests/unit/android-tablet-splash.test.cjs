const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')

const androidMain = path.resolve(__dirname, '../../android/app/src/main')

test('Android launch theme uses SplashScreen centered icon instead of stretched bitmap background', () => {
  const styles = fs.readFileSync(path.join(androidMain, 'res/values/styles.xml'), 'utf8')
  const launchStyle = styles.match(/<style name="AppTheme\.NoActionBarLaunch"[\s\S]*?<\/style>/)?.[0] || ''

  assert.match(launchStyle, /parent="Theme\.SplashScreen"/)
  assert.match(launchStyle, /<item name="windowSplashScreenBackground">@color\/splash_background<\/item>/)
  assert.match(launchStyle, /<item name="windowSplashScreenAnimatedIcon">@drawable\/splash_icon<\/item>/)
  assert.match(launchStyle, /<item name="postSplashScreenTheme">@style\/AppTheme\.NoActionBar<\/item>/)
  assert.doesNotMatch(launchStyle, /android:background/)

  assert.ok(fs.existsSync(path.join(androidMain, 'res/drawable/splash_icon.xml')))
  assert.ok(fs.existsSync(path.join(androidMain, 'res/drawable/splash.xml')))
  assert.ok(fs.existsSync(path.join(androidMain, 'res/values/colors.xml')))
  assert.ok(fs.existsSync(path.join(androidMain, 'res/values-night/colors.xml')))

  const resEntries = fs.readdirSync(path.join(androidMain, 'res'), { recursive: true })
  assert.deepEqual(
    resEntries.filter(entry => String(entry).endsWith('splash.png')),
    [],
  )

  const mainActivity = fs.readFileSync(path.join(androidMain, 'java/cn/trailsnap/app/MainActivity.java'), 'utf8')
  const installIdx = mainActivity.indexOf('SplashScreen.installSplashScreen(this);')
  const superIdx = mainActivity.indexOf('super.onCreate(savedInstanceState);')
  assert.ok(installIdx !== -1 && installIdx < superIdx)
})

test('Android manifest and Huawei EasyGo config opt into full-screen tablet landscape', () => {
  const manifest = fs.readFileSync(path.join(androidMain, 'AndroidManifest.xml'), 'utf8')
  assert.match(manifest, /android:resizeableActivity="true"/)
  assert.match(manifest, /android:screenOrientation="fullUser"/)
  assert.match(manifest, /android:name="EasyGoClient"\s+android:value="true"/)
  assert.match(manifest, /PROPERTY_COMPAT_ALLOW_ORIENTATION_OVERRIDE/)
  assert.match(manifest, /PROPERTY_COMPAT_ALLOW_MIN_ASPECT_RATIO_OVERRIDE/)

  const easyGo = JSON.parse(fs.readFileSync(path.join(androidMain, 'assets/easygo.json'), 'utf8'))
  assert.equal(easyGo.client, 'cn.trailsnap.app')
  const magicWindow = easyGo.logicEntities?.[0]
  assert.equal(magicWindow?.head?.function, 'magicwindow')
  assert.equal(magicWindow?.body?.excludeDevice, 'PAD|FOLD')
  assert.deepEqual(magicWindow?.body?.Activities, [
    { name: 'cn.trailsnap.app.MainActivity', defaultFullScreen: 'true' },
  ])
})
