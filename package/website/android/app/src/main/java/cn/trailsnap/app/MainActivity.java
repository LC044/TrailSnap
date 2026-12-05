package cn.trailsnap.app;

import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.os.Bundle;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodInfo;
import android.view.inputmethod.InputMethodManager;
import android.webkit.JavascriptInterface;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.widget.EditText;
import androidx.core.graphics.Insets;
import androidx.core.splashscreen.SplashScreen;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import com.getcapacitor.BridgeActivity;
import com.getcapacitor.PluginHandle;
import com.getcapacitor.WebViewListener;
import java.util.List;
import java.util.Locale;
import org.json.JSONArray;
import org.json.JSONObject;

public class MainActivity extends BridgeActivity {
    private final Handler uiHandler = new Handler(Looper.getMainLooper());

    /**
     * 电视原生输入法锚点：一个 1x1、透明的 EditText。
     * WebView 里用 input.focus() 触发 IME 是不行的 —— 那次 focus 不是"用户操作"，
     * 系统会直接忽略。真 EditText 拿到焦点才会有 InputConnection，IME 才肯显示。
     * 仅电视端使用，手机/平板完全不走这条路径。
     */
    private EditText imeSink;
    /** 当前正在编辑的字段 key（server / user / pass），由 JS 传入 */
    private String imeKey = "";
    /** 程序化 setText 时不要回推给 JS，否则会死循环 */
    private boolean imePushing = false;

    /** 缓存电视判定，避免每次按键都查一遍 PackageManager。 */
    private Boolean tvDeviceCache;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        SplashScreen.installSplashScreen(this);
        registerPlugin(GalleryBackupPlugin.class);
        registerPlugin(LanDiscoveryPlugin.class);
        registerPlugin(AppUpdaterPlugin.class);
        registerPlugin(NativeNetworkPolicyPlugin.class);
        super.onCreate(savedInstanceState);
        bridge.setWebViewClient(new OfflineOnlyWebViewClient(bridge, this));

        // ---- 以下全部只在电视端执行，手机/平板保持主线原有行为 ----
        if (isTvDevice()) {
            tuneWebView();
            installTvKeyboardBridge();
        }

        configureEdgeToEdge();
        handleGalleryBackupAction(getIntent());
    }

    /**
     * 电视 WebView 的显示参数：不同品牌电视的系统默认值差别很大，
     * 这里全部钉死，保证版式在任何机器上都按 1:1 的 CSS 像素算，不被系统放缩打乱。
     * · textZoom=100：部分电视「字体大小」设为「大」时，WebView 会把文字放大到 130%，
     *   卡片里的字就会顶出边界 —— 电视端版式是自己画的，必须按 100% 走；
     * · 关掉缩放：电视没有触摸屏，但个别遥控器/飞鼠会触发双击缩放，误触就把整页缩花了。
     */
    private void tuneWebView() {
        try {
            WebView webView = bridge != null ? bridge.getWebView() : null;
            if (webView == null) return;
            WebSettings ws = webView.getSettings();
            ws.setTextZoom(100);
            ws.setSupportZoom(false);
            ws.setBuiltInZoomControls(false);
            ws.setDisplayZoomControls(false);
            ws.setLoadWithOverviewMode(true);
            ws.setUseWideViewPort(true);
        } catch (Throwable ignored) {
            // 老机型个别 WebSettings 调用会抛异常，不能因为设置失败就起不来
        }
    }

    // 注意：Activity.onResume() 是 public，重写时不能写成 protected，
    // 否则 javac 报 "attempting to assign weaker access privileges; was public"。
    @Override
    public void onResume() {
        super.onResume();
        // 仅电视端：让 WebView 获得焦点，使遥控器方向键/确认键事件能进入网页 JS。
        // 输入法开着的时候别抢焦点，否则 IME 会被打断。
        // 手机/平板不抢焦点，否则会打断用户正在进行的输入。
        if (!isTvDevice()) return;
        if (isImeVisible()) return;
        if (bridge != null && bridge.getWebView() != null) {
            WebView webView = bridge.getWebView();
            webView.setFocusable(true);
            webView.setFocusableInTouchMode(true);
            webView.requestFocus();
        }
    }

    /**
     * 电视设备判定：有 Leanback（Android TV / Google TV）或没有触摸屏。
     * 注意这里只在原生侧用；网页侧的电视判定在 src/tv/detect.ts，
     * 以构建期 VITE_FORCE_TV 为主，避免索尼等机型 UA 识别不到。
     */
    private boolean isTvDevice() {
        if (tvDeviceCache != null) return tvDeviceCache;
        boolean tv;
        try {
            PackageManager pm = getPackageManager();
            tv = pm.hasSystemFeature(PackageManager.FEATURE_LEANBACK)
                || pm.hasSystemFeature("android.hardware.type.television")
                || pm.hasSystemFeature("android.software.leanback_only")
                || !pm.hasSystemFeature(PackageManager.FEATURE_TOUCHSCREEN);
        } catch (Throwable t) {
            tv = false;
        }
        tvDeviceCache = tv;
        return tv;
    }

    /**
     * 遥控器按键 → 网页可识别的 key 名。
     * 电视上用户只有这几类键可用，所以映射必须全覆盖，不能留「按了没反应」的键：
     *   方向键系列：DPAD_*，另外很多电视把「频道+/-」「上一页/下一页」也当成上下键用；
     *   OK 键系列：DPAD_CENTER / ENTER / NUMPAD_ENTER / BUTTON_A（部分手柄型遥控器）；
     *   菜单键：MENU（有的机型发 SETTINGS，索尼/部分国产电视发 TV_CONTENTS_MENU 或 INFO）。
     *   媒体键：PLAY_PAUSE / PLAY / PAUSE / STOP —— 播放器里按它就是播/暂停/停。
     * 没映射到的一律返回 null，交回系统（音量、电源等）。
     */
    private static String dpadToKey(int keyCode) {
        switch (keyCode) {
            case KeyEvent.KEYCODE_DPAD_UP:
            case KeyEvent.KEYCODE_CHANNEL_UP:
            case KeyEvent.KEYCODE_PAGE_UP: return "ArrowUp";
            case KeyEvent.KEYCODE_DPAD_DOWN:
            case KeyEvent.KEYCODE_CHANNEL_DOWN:
            case KeyEvent.KEYCODE_PAGE_DOWN: return "ArrowDown";
            case KeyEvent.KEYCODE_DPAD_LEFT: return "ArrowLeft";
            case KeyEvent.KEYCODE_DPAD_RIGHT: return "ArrowRight";
            case KeyEvent.KEYCODE_DPAD_CENTER:
            case KeyEvent.KEYCODE_ENTER:
            case KeyEvent.KEYCODE_NUMPAD_ENTER:
            case KeyEvent.KEYCODE_BUTTON_A: return "Enter";
            case KeyEvent.KEYCODE_MENU:
            case KeyEvent.KEYCODE_SETTINGS:
            case KeyEvent.KEYCODE_TV_CONTENTS_MENU:
            case KeyEvent.KEYCODE_INFO: return "ContextMenu";
            case KeyEvent.KEYCODE_MEDIA_PLAY_PAUSE: return "MediaPlayPause";
            case KeyEvent.KEYCODE_MEDIA_PLAY: return "MediaPlay";
            case KeyEvent.KEYCODE_MEDIA_PAUSE: return "MediaPause";
            case KeyEvent.KEYCODE_MEDIA_STOP: return "MediaStop";
            default: return null;
        }
    }

    /**
     * 电视遥控器按键桥：Android WebView 对 DPAD 默认走「原生焦点跳转」，
     * 很多机型根本不派发 JS keydown，电视端界面（自绘焦点环）就完全动不了。
     * 这里统一拦下来，转成一个 KeyboardEvent 派发给网页；返回 true 表示自己消费掉，
     * 避免 WebView 再跳一次（会一次按键走两格）。
     *
     * 返回键也必须自己拦（交给 Capacitor 的 backButton 事件在部分 Android 9 电视上
     * 监听没生效，按一下 Activity 直接被 finish）。现在改成注入 window.__tvBack()，
     * 由网页决定是关弹层 / 回上一级 / 还是连按两次才真退出。
     *
     * 例外（重要）：输入法显示期间不能拦，方向键/OK 必须交给 IME 去选字，
     * 否则遥控器选词的键盘会被我们吃掉按键，等于不能输入。
     */
    @Override
    public boolean dispatchKeyEvent(KeyEvent event) {
        if (!isTvDevice()) return super.dispatchKeyEvent(event);

        if (event.getKeyCode() == KeyEvent.KEYCODE_BACK) {
            if (event.getAction() == KeyEvent.ACTION_DOWN) handleTvBack();
            return true;
        }

        if (isImeVisible()) return super.dispatchKeyEvent(event);
        String key = dpadToKey(event.getKeyCode());
        if (key == null) return super.dispatchKeyEvent(event);
        if (event.getAction() == KeyEvent.ACTION_DOWN) {
            WebView webView = bridge != null ? bridge.getWebView() : null;
            if (webView != null) {
                webView.evaluateJavascript("window.__tvKey&&window.__tvKey('" + key + "')", null);
            }
        }
        return true;
    }

    /**
     * 返回键唯一入口。
     * 1. 输入法弹着 → 只收键盘，不返回上一级（用户的本意是「收起键盘」）。
     * 2. 网页有 __tvBack → 交给它，永远不 finish（退出由网页连按两次确认后自己调 exitApp）。
     * 3. 网页还没加载好（__tvBack 不存在）→ 兜底 finish，避免真的卡死。
     */
    private void handleTvBack() {
        if (isImeVisible()) {
            hideImeNow();
            return;
        }
        WebView webView = bridge != null ? bridge.getWebView() : null;
        if (webView == null) {
            finish();
            return;
        }
        webView.evaluateJavascript(
            "window.__tvBack?String(window.__tvBack()):'NO'",
            value -> {
                // evaluateJavascript 回的是 JSON：网页处理了 → "1"，函数不存在 → "\"NO\""
                if (value != null && value.replace("\"", "").trim().equals("NO")) finish();
            });
    }

    /** Android 9 上部分机型的返回键走 onBackPressed 而不是 dispatchKeyEvent，这里兜一层。 */
    @Override
    public void onBackPressed() {
        if (isTvDevice()) {
            handleTvBack();
            return;
        }
        super.onBackPressed();
    }

    /* ================= 电视自带输入法桥（仅电视端） =================
       JS 侧接口（window.TvNative）：
         beginInput(key, value, isPassword)  开始编辑某个字段，弹出系统输入法
         endInput()                          收起输入法、把焦点还给 WebView
         imeState()                          返回 JSON：装了哪些输入法 / 启用了哪些 / 键盘是否可见
         openImeSettings()                   跳到系统「输入法」设置页
       输入过程中，IME 的文本通过 TextWatcher 实时回推 window.__tvImeText(key, text)；
       弹出结果通过 window.__tvIme(code) 回报：0=成功 1=系统里没有启用的输入法 2=调不起来。 */
    private void installTvKeyboardBridge() {
        WebView webView = bridge != null ? bridge.getWebView() : null;
        if (webView == null) return;
        // 重复调用同名接口只是覆盖，无害；页面重载后必须再挂一次（接口只对之后加载的页面生效）
        webView.addJavascriptInterface(new TvKeyboardBridge(), "TvNative");
    }

    private void ensureImeSink() {
        if (imeSink != null) return;
        WebView webView = bridge != null ? bridge.getWebView() : null;
        if (webView == null) return;

        // 挂载点很关键：Capacitor 的 WebView 父容器是 CoordinatorLayout，
        // 往里 addView 会因为 LayoutParams 类型转换出问题；android.R.id.content 是
        // 标准的 FrameLayout，塞 1x1 子 View 绝对安全，也不会影响 WebView 布局。
        ViewGroup host = null;
        View content = findViewById(android.R.id.content);
        if (content instanceof ViewGroup) host = (ViewGroup) content;
        if (host == null) {
            View decor = getWindow() != null ? getWindow().getDecorView() : null;
            if (decor instanceof ViewGroup) host = (ViewGroup) decor;
        }
        if (host == null) return;

        EditText e = new EditText(this);
        // 不用 setAlpha(0)：个别 IME 会因为"不可见"拒绝绑定。1x1 + 全透明配色已经看不见了。
        e.setBackgroundColor(Color.TRANSPARENT);
        e.setTextColor(Color.TRANSPARENT);
        e.setCursorVisible(false);
        e.setIncludeFontPadding(false);
        e.setInputType(InputType.TYPE_CLASS_TEXT);
        e.setImeOptions(EditorInfo.IME_FLAG_NO_EXTRACT_UI | EditorInfo.IME_ACTION_NONE);
        e.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
            @Override public void onTextChanged(CharSequence s, int start, int before, int count) {}
            @Override public void afterTextChanged(Editable s) {
                if (imePushing || imeKey.isEmpty()) return;
                pushImeText(s == null ? "" : s.toString());
            }
        });
        try {
            host.addView(e, new ViewGroup.LayoutParams(1, 1));
        } catch (Exception ex) {
            return;
        }
        imeSink = e;
    }

    private void pushImeText(String text) {
        WebView webView = bridge != null ? bridge.getWebView() : null;
        if (webView == null) return;
        String js = "window.__tvImeText&&window.__tvImeText("
            + JSONObject.quote(imeKey) + "," + JSONObject.quote(text) + ")";
        webView.evaluateJavascript(js, null);
    }

    private void reportIme(int code) {
        WebView webView = bridge != null ? bridge.getWebView() : null;
        if (webView == null) return;
        webView.evaluateJavascript("window.__tvIme&&window.__tvIme(" + code + ")", null);
    }

    /** 键盘是否真的显示出来了。insets 比 InputMethodManager.isActive() 可靠：
     *  isActive() 只表示"IME 已绑定到本应用"，键盘藏着也返回 true。 */
    private boolean isImeVisible() {
        if (bridge == null) return false;
        WebView webView = bridge.getWebView();
        if (webView == null) return false;
        View anchor = (View) webView.getParent();
        WindowInsetsCompat insets = ViewCompat.getRootWindowInsets(anchor != null ? anchor : webView);
        return insets != null && insets.isVisible(WindowInsetsCompat.Type.ime());
    }

    /** 收起键盘并把焦点还给 WebView。返回键第一下、以及输入法被外部打断时用。 */
    private void hideImeNow() {
        InputMethodManager imm = (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
        if (imm != null && imeSink != null) {
            imm.hideSoftInputFromWindow(imeSink.getWindowToken(), 0);
        }
        imeKey = "";
        if (imeSink != null) imeSink.clearFocus();
        WebView webView = bridge != null ? bridge.getWebView() : null;
        if (webView == null) return;
        webView.setFocusable(true);
        webView.setFocusableInTouchMode(true);
        webView.requestFocus();
        // 通知网页退出编辑态，否则焦点环会停在"正在编辑"
        webView.evaluateJavascript("window.__tvImeClosed&&window.__tvImeClosed()", null);
    }

    private boolean hasEnabledIme() {
        InputMethodManager imm = (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
        if (imm == null) return false;
        List<InputMethodInfo> list = imm.getEnabledInputMethodList();
        return list != null && !list.isEmpty();
    }

    /** 分三档把键盘调出来：0=立刻 1=300ms 后 2=600ms 后（toggleSoftInput 硬拉）。
     *  电视 IME 很挑：第一次 FORCED 常年不亮，必须给第二次、第三次机会。 */
    private void tryShowIme(int attempt) {
        if (imeSink == null) { reportIme(2); return; }
        if (isImeVisible()) { reportIme(0); return; }
        InputMethodManager imm = (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
        if (imm == null) { reportIme(2); return; }

        if (attempt == 0) {
            imeSink.setFocusable(true);
            imeSink.setFocusableInTouchMode(true);
            imeSink.requestFocus();
            imeSink.setShowSoftInputOnFocus(true);
            imm.restartInput(imeSink);
            imm.showSoftInput(imeSink, InputMethodManager.SHOW_FORCED);
            uiHandler.postDelayed(() -> tryShowIme(1), 300);
        } else if (attempt == 1) {
            if (!imeSink.hasFocus()) imeSink.requestFocus();
            imm.showSoftInput(imeSink, InputMethodManager.SHOW_FORCED);
            uiHandler.postDelayed(() -> tryShowIme(2), 300);
        } else {
            imm.toggleSoftInput(InputMethodManager.SHOW_FORCED, 0);
            uiHandler.postDelayed(() -> {
                if (isImeVisible()) { reportIme(0); return; }
                reportIme(hasEnabledIme() ? 2 : 1);
            }, 360);
        }
    }

    public class TvKeyboardBridge {
        @JavascriptInterface
        public void beginInput(String key, String value, boolean password) {
            final String k = key == null ? "" : key;
            final String v = value == null ? "" : value;
            final boolean pw = password;
            runOnUiThread(() -> {
                WebView webView = bridge != null ? bridge.getWebView() : null;
                InputMethodManager imm =
                    (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
                if (webView == null || imm == null) { reportIme(2); return; }
                ensureImeSink();
                if (imeSink == null) { reportIme(2); return; }
                if (!hasEnabledIme()) { reportIme(1); return; }

                imeKey = k;
                imePushing = true;
                // 不要加 NO_SUGGESTIONS：中文输入法靠候选栏选字，关掉就打不了汉字
                if (pw) {
                    imeSink.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_PASSWORD);
                } else {
                    imeSink.setInputType(InputType.TYPE_CLASS_TEXT);
                }
                imeSink.setText(v);
                try { imeSink.setSelection(imeSink.getText().length()); } catch (Exception ignore) {}
                imePushing = false;

                tryShowIme(0);
            });
        }

        @JavascriptInterface
        public void endInput() {
            runOnUiThread(() -> {
                InputMethodManager imm =
                    (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
                if (imm != null && imeSink != null) {
                    imm.hideSoftInputFromWindow(imeSink.getWindowToken(), 0);
                }
                imeKey = "";
                if (imeSink != null) imeSink.clearFocus();
                WebView webView = bridge != null ? bridge.getWebView() : null;
                if (webView != null) {
                    webView.setFocusable(true);
                    webView.setFocusableInTouchMode(true);
                    webView.requestFocus();
                }
            });
        }

        @JavascriptInterface
        public String imeState() {
            try {
                JSONObject o = new JSONObject();
                InputMethodManager imm =
                    (InputMethodManager) getSystemService(Context.INPUT_METHOD_SERVICE);
                JSONArray all = new JSONArray();
                JSONArray en = new JSONArray();
                if (imm != null) {
                    for (InputMethodInfo info : imm.getInputMethodList()) {
                        all.put(info.loadLabel(getPackageManager()).toString() + " (" + info.getPackageName() + ")");
                    }
                    for (InputMethodInfo info : imm.getEnabledInputMethodList()) {
                        en.put(info.loadLabel(getPackageManager()).toString() + " (" + info.getPackageName() + ")");
                    }
                    o.put("active", imm.isActive());
                }
                o.put("installed", all);
                o.put("enabled", en);
                o.put("visible", isImeVisible());
                o.put("sdk", Build.VERSION.SDK_INT);
                o.put("device", Build.MANUFACTURER + " " + Build.MODEL);
                o.put("tv", isTvDevice());
                return o.toString();
            } catch (Exception ex) {
                return "{}";
            }
        }

        @JavascriptInterface
        public void openImeSettings() {
            runOnUiThread(() -> {
                try {
                    startActivity(new Intent(android.provider.Settings.ACTION_INPUT_METHOD_SETTINGS));
                } catch (Exception ex) {
                    try {
                        startActivity(new Intent(android.provider.Settings.ACTION_SETTINGS));
                    } catch (Exception ignore) {}
                }
            });
        }
    }

    private void configureEdgeToEdge() {
        WindowCompat.enableEdgeToEdge(getWindow());
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            WindowManager.LayoutParams attributes = getWindow().getAttributes();
            attributes.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
            getWindow().setAttributes(attributes);
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            getWindow().setStatusBarContrastEnforced(false);
            getWindow().setNavigationBarContrastEnforced(false);
        }

        View container = (View) bridge.getWebView().getParent();
        ViewCompat.setOnApplyWindowInsetsListener(container, (view, insets) -> {
            // Keep the WebView behind system bars. Resize only for the keyboard.
            // 保留主线的键盘安全区：Android 11+ 手机/平板在 edge-to-edge 下靠这个 padding
            // 把内容顶到键盘上方，去掉就会遮挡输入框。电视端有 tvEngine 自己排版，
            // 且电视没有软键盘弹出场景，这段 padding 对电视无害，因此不做设备区分。
            boolean keyboardVisible = insets.isVisible(WindowInsetsCompat.Type.ime());
            Insets keyboard = insets.getInsets(WindowInsetsCompat.Type.ime());
            view.setPadding(0, 0, 0, keyboardVisible ? keyboard.bottom : 0);
            publishSafeArea(insets);
            // CSS owns system-bar spacing; prevent WebView from applying it again.
            return new WindowInsetsCompat.Builder(insets)
                .setInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout(), Insets.NONE)
                .setInsets(WindowInsetsCompat.Type.ime(), Insets.NONE)
                .build();
        });
        bridge.addWebViewListener(new WebViewListener() {
            @Override
            public void onPageCommitVisible(WebView view, String url) {
                ViewCompat.requestApplyInsets(container);
            }

            @Override
            public void onPageLoaded(WebView view) {
                // Republish after reload even when the native insets did not change.
                ViewCompat.requestApplyInsets(container);
            }
        });
        ViewCompat.requestApplyInsets(container);
    }

    private void publishSafeArea(WindowInsetsCompat insets) {
        Insets safeArea = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
        float density = getResources().getDisplayMetrics().density;
        int bottom = insets.isVisible(WindowInsetsCompat.Type.ime()) ? 0 : safeArea.bottom;
        String script = String.format(Locale.US,
            "(function(){if(!document.documentElement)return;var s=document.documentElement.style;"
                + "s.setProperty('--safe-area-inset-top','%.2fpx');"
                + "s.setProperty('--safe-area-inset-right','%.2fpx');"
                + "s.setProperty('--safe-area-inset-bottom','%.2fpx');"
                + "s.setProperty('--safe-area-inset-left','%.2fpx');})()",
            safeArea.top / density, safeArea.right / density, bottom / density, safeArea.left / density);
        bridge.getWebView().evaluateJavascript(script, null);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleGalleryBackupAction(intent);
    }

    private void handleGalleryBackupAction(Intent intent) {
        if (intent == null || bridge == null) return;
        String action = intent.getStringExtra(GalleryBackupPlugin.EXTRA_NOTIFICATION_ACTION);
        if (action == null) return;
        PluginHandle handle = bridge.getPlugin("GalleryBackup");
        if (handle != null && handle.getInstance() instanceof GalleryBackupPlugin) {
            ((GalleryBackupPlugin) handle.getInstance()).handleNotificationAction(action);
        }
        intent.removeExtra(GalleryBackupPlugin.EXTRA_NOTIFICATION_ACTION);
    }
}