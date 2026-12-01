package cn.trailsnap.app;

import android.Manifest;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.ContentResolver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.database.Cursor;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.Uri;
import android.os.Bundle;
import android.os.Build;
import android.os.Environment;
import android.os.ParcelFileDescriptor;
import android.provider.MediaStore;

import com.getcapacitor.JSArray;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.PermissionState;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.getcapacitor.annotation.Permission;
import com.getcapacitor.annotation.PermissionCallback;

import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

@CapacitorPlugin(
    name = "GalleryBackup",
    permissions = {
        @Permission(alias = "legacyStorage", strings = { Manifest.permission.READ_EXTERNAL_STORAGE }),
        @Permission(alias = "images", strings = { Manifest.permission.READ_MEDIA_IMAGES }),
        @Permission(alias = "videos", strings = { Manifest.permission.READ_MEDIA_VIDEO }),
        @Permission(alias = "selectedMedia", strings = { Manifest.permission.READ_MEDIA_VISUAL_USER_SELECTED }),
        @Permission(alias = "mediaLocation", strings = { Manifest.permission.ACCESS_MEDIA_LOCATION }),
        @Permission(alias = "notifications", strings = { Manifest.permission.POST_NOTIFICATIONS })
    }
)
public class GalleryBackupPlugin extends Plugin {
    // Capacitor dispatches plugin calls on its bridge thread. Keep disk work
    // off that thread so hashing and exporting really overlap across assets.
    private final ExecutorService mediaIo = Executors.newFixedThreadPool(4);

    @Override
    protected void handleOnDestroy() {
        mediaIo.shutdownNow();
        super.handleOnDestroy();
    }

    private static final int MAX_PAGE_SIZE = 100;
    private static final String NOTIFICATION_CHANNEL_ID = "gallery_backup";
    private static final int NOTIFICATION_ID = 4701;
    private static final String PREFS_NAME = "gallery_backup_native";
    private static final String PREF_PENDING_ACTION = "pending_action";
    public static final String EXTRA_NOTIFICATION_ACTION = "gallery_backup_action";

    @PluginMethod
    public void requestGalleryPermission(PluginCall call) {
        if (galleryPermissionGranted() && originalMediaPermissionGranted()) {
            permissionResult(call);
            return;
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                requestPermissionForAliases(new String[] { "images", "videos", "selectedMedia", "mediaLocation" }, call, "galleryPermissionCallback");
            } else {
                requestPermissionForAliases(new String[] { "images", "videos", "mediaLocation" }, call, "galleryPermissionCallback");
            }
        } else if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
            requestPermissionForAliases(new String[] { "legacyStorage", "mediaLocation" }, call, "galleryPermissionCallback");
        } else {
            requestPermissionForAlias("legacyStorage", call, "galleryPermissionCallback");
        }
    }

    @PermissionCallback
    private void galleryPermissionCallback(PluginCall call) {
        permissionResult(call);
    }

    private void permissionResult(PluginCall call) {
        JSObject result = new JSObject();
        result.put("granted", galleryPermissionGranted() && originalMediaPermissionGranted());
        result.put("galleryGranted", galleryPermissionGranted());
        result.put("imageGranted", imagePermissionGranted());
        result.put("videoGranted", videoPermissionGranted());
        result.put("originalGranted", originalMediaPermissionGranted());
        call.resolve(result);
    }

    private boolean galleryPermissionGranted() {
        return imagePermissionGranted() && videoPermissionGranted();
    }

    private boolean selectedMediaPermissionGranted() {
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE &&
            getPermissionState("selectedMedia") == PermissionState.GRANTED;
    }

    private boolean imagePermissionGranted() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) {
            return getPermissionState("legacyStorage") == PermissionState.GRANTED;
        }
        return getPermissionState("images") == PermissionState.GRANTED || selectedMediaPermissionGranted();
    }

    private boolean videoPermissionGranted() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU) {
            return getPermissionState("legacyStorage") == PermissionState.GRANTED;
        }
        return getPermissionState("videos") == PermissionState.GRANTED || selectedMediaPermissionGranted();
    }

    private boolean originalMediaPermissionGranted() {
        return Build.VERSION.SDK_INT < Build.VERSION_CODES.Q ||
            getPermissionState("mediaLocation") == PermissionState.GRANTED;
    }

    @PluginMethod
    public void requestNotificationPermission(PluginCall call) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU || getPermissionState("notifications") == PermissionState.GRANTED) {
            notificationPermissionResult(call);
            return;
        }
        requestPermissionForAlias("notifications", call, "notificationPermissionCallback");
    }

    @PermissionCallback
    private void notificationPermissionCallback(PluginCall call) {
        notificationPermissionResult(call);
    }

    private void notificationPermissionResult(PluginCall call) {
        JSObject result = new JSObject();
        result.put("granted", Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
            getPermissionState("notifications") == PermissionState.GRANTED);
        call.resolve(result);
    }

    @PluginMethod
    public void listAssets(PluginCall call) {
        if (!galleryPermissionGranted()) {
            call.reject("图库权限未授权", "PERMISSION_DENIED");
            return;
        }
        int limit = Math.min(Math.max(call.getInt("limit", 40), 1), MAX_PAGE_SIZE);
        boolean includeVideos = call.getBoolean("includeVideos", true);
        long imageModified = numericCursor(call.getData().opt("imageModified"));
        long imageId = numericCursor(call.getData().opt("imageId"));
        long videoModified = numericCursor(call.getData().opt("videoModified"));
        long videoId = numericCursor(call.getData().opt("videoId"));
        long companionVideoId = numericCursor(call.getData().opt("companionVideoId"));
        List<String> sourcePaths = readSourcePaths(call);

        try {
            List<Asset> images = query(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, "image", imageModified, imageId, limit, sourcePaths, false);
            List<Asset> regularVideos = includeVideos && videoPermissionGranted()
                ? query(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, "video", videoModified, videoId, limit, sourcePaths, false)
                : new ArrayList<>();
            // A fresh image scan already discovers each image's companion by
            // name. Starting the late-companion probe at video id 0 would walk
            // the entire historical video library again and return old live
            // photos as if they were new backup work.
            boolean initializeCompanionCursor = shouldInitializeCompanionCursor(companionVideoId, imageModified, imageId);
            long companionBaselineId = initializeCompanionCursor && videoPermissionGranted()
                ? latestAssetId(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, sourcePaths)
                : companionVideoId;
            List<Asset> probedVideos = videoPermissionGranted() && !initializeCompanionCursor
                ? query(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, "video", 0L, companionVideoId, limit, sourcePaths, true)
                : new ArrayList<>();
            List<Asset> companionProbes = new ArrayList<>(images);
            companionProbes.addAll(regularVideos);
            companionProbes.addAll(probedVideos);
            attachLiveCompanions(companionProbes);

            Set<Long> currentImageIds = new HashSet<>();
            for (Asset image : images) currentImageIds.add(image.id);
            Map<Long, Asset> videoAssets = new LinkedHashMap<>();
            for (Asset video : regularVideos) videoAssets.put(video.id, video);
            for (Asset video : probedVideos) {
                if (video.liveCompanion != null && !currentImageIds.contains(video.liveCompanion.id)) {
                    videoAssets.putIfAbsent(video.id, video);
                }
            }
            List<Asset> merged = new ArrayList<>();
            merged.addAll(images);
            merged.addAll(videoAssets.values());
            merged.sort(Comparator.comparingLong((Asset asset) -> asset.modifiedMs)
                .thenComparing(asset -> asset.kind)
                .thenComparingLong(asset -> asset.id));

            JSArray items = new JSArray();
            long nextImageModified = imageModified, nextImageId = imageId;
            for (Asset asset : merged) {
                items.put(asset.toJson());
                if ("image".equals(asset.kind)) {
                    nextImageModified = asset.modifiedMs;
                    nextImageId = asset.id;
                }
            }
            long nextVideoModified = videoModified, nextVideoId = videoId;
            if (!regularVideos.isEmpty()) {
                Asset lastRegularVideo = regularVideos.get(regularVideos.size() - 1);
                nextVideoModified = lastRegularVideo.modifiedMs;
                nextVideoId = lastRegularVideo.id;
            }
            long nextCompanionVideoId = companionBaselineId;
            if (!probedVideos.isEmpty()) nextCompanionVideoId = probedVideos.get(probedVideos.size() - 1).id;
            JSObject result = new JSObject();
            result.put("assets", items);
            result.put("imageModified", nextImageModified);
            result.put("imageId", nextImageId);
            result.put("videoModified", nextVideoModified);
            result.put("videoId", nextVideoId);
            result.put("companionVideoId", nextCompanionVideoId);
            result.put("hasMore", images.size() == limit || regularVideos.size() == limit || probedVideos.size() == limit);
            call.resolve(result);
        } catch (Exception error) {
            call.reject("读取图库失败", error);
        }
    }

    @PluginMethod
    public void countAssets(PluginCall call) {
        if (!galleryPermissionGranted()) {
            call.reject("图库权限未授权", "PERMISSION_DENIED");
            return;
        }
        boolean includeVideos = call.getBoolean("includeVideos", true);
        long imageModified = numericCursor(call.getData().opt("imageModified"));
        long imageId = numericCursor(call.getData().opt("imageId"));
        long videoModified = numericCursor(call.getData().opt("videoModified"));
        long videoId = numericCursor(call.getData().opt("videoId"));
        List<String> sourcePaths = readSourcePaths(call);
        try {
            long[] imageStats = count(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, imageModified, imageId, sourcePaths);
            long[] videoStats = includeVideos && videoPermissionGranted()
                ? count(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, videoModified, videoId, sourcePaths)
                : new long[] { 0L, 0L };
            JSObject result = new JSObject();
            result.put("count", imageStats[0] + videoStats[0]);
            result.put("bytes", imageStats[1] + videoStats[1]);
            call.resolve(result);
        } catch (Exception error) {
            call.reject("统计图库失败", error);
        }
    }

    private long[] count(Uri collection, long afterModifiedMs, long afterId, List<String> sourcePaths) {
        SelectionSpec selection = buildSelection(afterModifiedMs, afterId, sourcePaths);
        long count = 0L, bytes = 0L;
        try (Cursor cursor = getContext().getContentResolver().query(
            collection,
            new String[] { MediaStore.MediaColumns._ID, MediaStore.MediaColumns.SIZE },
            selection.where,
            selection.args,
            null
        )) {
            if (cursor == null) return new long[] { 0L, 0L };
            int sizeColumn = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.SIZE);
            while (cursor.moveToNext()) {
                count++;
                bytes += Math.max(0L, cursor.getLong(sizeColumn));
            }
        }
        return new long[] { count, bytes };
    }

    private long latestAssetId(Uri collection, List<String> sourcePaths) {
        StringBuilder where = new StringBuilder("1 = 1");
        List<String> args = new ArrayList<>();
        appendSourcePathSelection(where, args, sourcePaths);
        ContentResolver resolver = getContext().getContentResolver();
        Cursor queried;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Bundle queryArgs = new Bundle();
            queryArgs.putString(ContentResolver.QUERY_ARG_SQL_SELECTION, where.toString());
            queryArgs.putStringArray(ContentResolver.QUERY_ARG_SQL_SELECTION_ARGS, args.toArray(new String[0]));
            queryArgs.putStringArray(ContentResolver.QUERY_ARG_SORT_COLUMNS, new String[] { MediaStore.MediaColumns._ID });
            queryArgs.putInt(ContentResolver.QUERY_ARG_SORT_DIRECTION, ContentResolver.QUERY_SORT_DIRECTION_DESCENDING);
            queryArgs.putInt(ContentResolver.QUERY_ARG_LIMIT, 1);
            queried = resolver.query(collection, new String[] { MediaStore.MediaColumns._ID }, queryArgs, null);
        } else {
            queried = resolver.query(collection, new String[] { MediaStore.MediaColumns._ID }, where.toString(),
                args.toArray(new String[0]), MediaStore.MediaColumns._ID + " DESC LIMIT 1");
        }
        try (Cursor cursor = queried) {
            return cursor != null && cursor.moveToFirst() ? cursor.getLong(0) : 0L;
        }
    }

    static boolean shouldInitializeCompanionCursor(long companionVideoId, long imageModified, long imageId) {
        return companionVideoId == 0L && imageModified == 0L && imageId == 0L;
    }

    static long numericCursor(Object value) {
        // JSON represents small MediaStore IDs as Integer and timestamps as
        // Long. PluginCall.getLong only accepts Long, silently discarding IDs.
        return value instanceof Number ? Math.max(0L, ((Number) value).longValue()) : 0L;
    }

    static long chooseTakenMs(long dateTakenMs, long dateAddedSeconds) {
        return dateTakenMs > 0L ? dateTakenMs : Math.max(0L, dateAddedSeconds) * 1000L;
    }

    @PluginMethod
    public void listSourceFolders(PluginCall call) {
        if (!galleryPermissionGranted()) {
            call.reject("图库权限未授权", "PERMISSION_DENIED");
            return;
        }
        boolean includeVideos = call.getBoolean("includeVideos", true);
        try {
            Map<String, SourceFolder> folders = new LinkedHashMap<>();
            collectSourceFolders(MediaStore.Images.Media.EXTERNAL_CONTENT_URI, folders);
            if (includeVideos && videoPermissionGranted()) collectSourceFolders(MediaStore.Video.Media.EXTERNAL_CONTENT_URI, folders);
            List<SourceFolder> sorted = new ArrayList<>(folders.values());
            sorted.sort(Comparator.comparing(folder -> folder.name.toLowerCase()));
            JSArray values = new JSArray();
            for (SourceFolder folder : sorted) values.put(folder.toJson());
            JSObject result = new JSObject();
            result.put("folders", values);
            call.resolve(result);
        } catch (Exception error) {
            call.reject("读取本地相册目录失败", error);
        }
    }

    private void collectSourceFolders(Uri collection, Map<String, SourceFolder> folders) {
        boolean modern = Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q;
        String pathColumn = modern ? MediaStore.MediaColumns.RELATIVE_PATH : MediaStore.MediaColumns.DATA;
        String[] projection = { pathColumn, MediaStore.Images.ImageColumns.BUCKET_DISPLAY_NAME };
        try (Cursor cursor = getContext().getContentResolver().query(collection, projection, null, null, null)) {
            if (cursor == null) return;
            int pathIndex = cursor.getColumnIndexOrThrow(pathColumn);
            int nameIndex = cursor.getColumnIndex(MediaStore.Images.ImageColumns.BUCKET_DISPLAY_NAME);
            while (cursor.moveToNext()) {
                String rawPath = cursor.getString(pathIndex);
                if (rawPath == null || rawPath.isEmpty()) continue;
                String path = modern ? normalizeRelativePath(rawPath) : new File(rawPath).getParent();
                if (path == null || path.isEmpty()) continue;
                String displayName = nameIndex >= 0 ? cursor.getString(nameIndex) : null;
                SourceFolder folder = folders.get(path);
                if (folder == null) {
                    folder = new SourceFolder(path, displayName == null || displayName.isEmpty() ? lastPathSegment(path) : displayName);
                    folders.put(path, folder);
                }
                folder.count++;
            }
        }
    }

    @PluginMethod
    public void updateBackupNotification(PluginCall call) {
        createNotificationChannel();
        String state = call.getString("state", "running");
        int processed = Math.max(0, call.getInt("processed", 0));
        int total = Math.max(0, call.getInt("total", 0));
        int percent = Math.min(100, Math.max(0, call.getInt("percent", 0)));
        String speed = call.getString("speed", "");
        String currentFile = call.getString("currentFile", "");

        boolean paused = "paused".equals(state);
        boolean completed = "completed".equals(state);
        boolean error = "error".equals(state);
        String title = completed ? "手机备份完成" : error ? "手机备份已暂停" : paused ? "手机备份已暂停" : "正在备份手机图库";
        String summary;
        if (completed) {
            summary = "已处理 " + processed + " 项";
        } else if (error) {
            summary = currentFile.isEmpty() ? "点击 APP 查看详情" : currentFile;
        } else {
            summary = processed + " / " + total + (speed.isEmpty() ? "" : " · " + speed);
        }

        Intent contentIntent = new Intent(getContext(), MainActivity.class);
        contentIntent.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        contentIntent.putExtra(EXTRA_NOTIFICATION_ACTION, "open");
        PendingIntent contentPendingIntent = PendingIntent.getActivity(
            getContext(), 4700, contentIntent, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
        );
        NotificationCompat.Builder builder = new NotificationCompat.Builder(getContext(), NOTIFICATION_CHANNEL_ID)
            .setSmallIcon(android.R.drawable.stat_sys_upload)
            .setContentTitle(title)
            .setContentText(summary)
            .setSubText(currentFile.isEmpty() || error ? null : currentFile)
            .setOnlyAlertOnce(true)
            .setOngoing(!completed && !error)
            .setAutoCancel(completed || error)
            .setContentIntent(contentPendingIntent)
            .setPriority(NotificationCompat.PRIORITY_LOW)
            .setCategory(NotificationCompat.CATEGORY_PROGRESS);

        if (!completed && !error && total > 0) builder.setProgress(100, percent, false);
        if (!completed && !error) {
            String action = paused ? "resume" : "pause";
            String label = paused ? "继续" : "暂停";
            Intent actionIntent = new Intent(getContext(), MainActivity.class);
            actionIntent.setFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP | Intent.FLAG_ACTIVITY_CLEAR_TOP);
            actionIntent.putExtra(EXTRA_NOTIFICATION_ACTION, action);
            PendingIntent actionPendingIntent = PendingIntent.getActivity(
                getContext(), paused ? 4703 : 4702, actionIntent,
                PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE
            );
            builder.addAction(0, label, actionPendingIntent);
        }

        try {
            NotificationManagerCompat.from(getContext()).notify(NOTIFICATION_ID, builder.build());
        } catch (SecurityException ignored) {
            // Backup must continue even when the user declines notifications.
        }
        call.resolve();
    }

    private void createNotificationChannel() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return;
        NotificationManager manager = (NotificationManager) getContext().getSystemService(Context.NOTIFICATION_SERVICE);
        NotificationChannel channel = new NotificationChannel(
            NOTIFICATION_CHANNEL_ID, "手机图库备份", NotificationManager.IMPORTANCE_LOW
        );
        channel.setDescription("显示手机图库备份进度和上传速度");
        manager.createNotificationChannel(channel);
    }

    @PluginMethod
    public void cancelBackupNotification(PluginCall call) {
        NotificationManagerCompat.from(getContext()).cancel(NOTIFICATION_ID);
        call.resolve();
    }

    public void handleNotificationAction(String action) {
        if (!"pause".equals(action) && !"resume".equals(action) && !"open".equals(action)) return;
        getContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit().putString(PREF_PENDING_ACTION, action).apply();
        JSObject data = new JSObject();
        data.put("action", action);
        notifyListeners("notificationAction", data, true);
    }

    @PluginMethod
    public void consumeNotificationAction(PluginCall call) {
        SharedPreferences preferences = getContext().getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
        String action = preferences.getString(PREF_PENDING_ACTION, "");
        preferences.edit().remove(PREF_PENDING_ACTION).apply();
        JSObject result = new JSObject();
        result.put("action", action);
        call.resolve(result);
    }

    private List<Asset> query(Uri collection, String kind, long afterModifiedMs, long afterId, int limit, List<String> sourcePaths, boolean idOnly) {
        List<Asset> result = new ArrayList<>();
        boolean modern = Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q;
        String pathColumn = modern ? MediaStore.MediaColumns.RELATIVE_PATH : MediaStore.MediaColumns.DATA;
        String takenColumnName = "video".equals(kind)
            ? MediaStore.Video.VideoColumns.DATE_TAKEN
            : MediaStore.Images.ImageColumns.DATE_TAKEN;
        String[] projection = {
            MediaStore.MediaColumns._ID, MediaStore.MediaColumns.DISPLAY_NAME, MediaStore.MediaColumns.MIME_TYPE,
            MediaStore.MediaColumns.SIZE, MediaStore.MediaColumns.DATE_MODIFIED, takenColumnName,
            MediaStore.MediaColumns.DATE_ADDED, pathColumn
        };
        SelectionSpec selection = idOnly
            ? buildIdSelection(afterId, sourcePaths)
            : buildSelection(afterModifiedMs, afterId, sourcePaths);
        String order = idOnly
            ? MediaStore.MediaColumns._ID + " ASC LIMIT " + limit
            : MediaStore.MediaColumns.DATE_MODIFIED + " ASC, " + MediaStore.MediaColumns._ID + " ASC LIMIT " + limit;
        ContentResolver resolver = getContext().getContentResolver();
        Cursor queried;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            Bundle queryArgs = new Bundle();
            queryArgs.putString(ContentResolver.QUERY_ARG_SQL_SELECTION, selection.where);
            queryArgs.putStringArray(ContentResolver.QUERY_ARG_SQL_SELECTION_ARGS, selection.args);
            queryArgs.putStringArray(ContentResolver.QUERY_ARG_SORT_COLUMNS, idOnly
                ? new String[] { MediaStore.MediaColumns._ID }
                : new String[] { MediaStore.MediaColumns.DATE_MODIFIED, MediaStore.MediaColumns._ID });
            queryArgs.putInt(ContentResolver.QUERY_ARG_SORT_DIRECTION, ContentResolver.QUERY_SORT_DIRECTION_ASCENDING);
            queryArgs.putInt(ContentResolver.QUERY_ARG_LIMIT, limit);
            queried = resolver.query(collection, projection, queryArgs, null);
        } else {
            queried = resolver.query(collection, projection, selection.where, selection.args, order);
        }
        try (Cursor cursor = queried) {
            if (cursor == null) return result;
            int idColumn = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns._ID);
            int nameColumn = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.DISPLAY_NAME);
            int mimeColumn = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.MIME_TYPE);
            int sizeColumn = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.SIZE);
            int modifiedColumn = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.DATE_MODIFIED);
            int takenColumn = cursor.getColumnIndex(takenColumnName);
            int addedColumn = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.DATE_ADDED);
            int pathIndex = cursor.getColumnIndexOrThrow(pathColumn);
            while (result.size() < limit && cursor.moveToNext()) {
                long id = cursor.getLong(idColumn);
                long modifiedMs = cursor.getLong(modifiedColumn) * 1000L;
                if (!isAfterCursor(id, modifiedMs, afterId, afterModifiedMs, idOnly)) continue;
                String rawPath = cursor.getString(pathIndex);
                String relativePath = modern
                    ? normalizeRelativePath(rawPath)
                    : normalizeLegacyAssetPath(rawPath);
                String mediaDirectory = modern ? normalizeRelativePath(rawPath) : new File(rawPath).getParent();
                result.add(new Asset(
                    id,
                    kind,
                    cursor.getString(nameColumn),
                    cursor.getString(mimeColumn),
                    cursor.getLong(sizeColumn),
                    modifiedMs,
                    chooseTakenMs(takenColumn >= 0 ? cursor.getLong(takenColumn) : 0L, cursor.getLong(addedColumn)),
                    relativePath,
                    mediaDirectory,
                    Uri.withAppendedPath(collection, String.valueOf(id))
                ));
            }
        }
        return result;
    }

    static boolean isAfterCursor(long id, long modifiedMs, long afterId, long afterModifiedMs, boolean idOnly) {
        return idOnly ? id > afterId
            : modifiedMs > afterModifiedMs || (modifiedMs == afterModifiedMs && id > afterId);
    }

    private List<String> readSourcePaths(PluginCall call) {
        List<String> result = new ArrayList<>();
        JSArray values = call.getArray("sourcePaths", new JSArray());
        for (int index = 0; index < values.length(); index++) {
            String value = values.optString(index, "");
            if (!value.isEmpty()) result.add(Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q ? normalizeRelativePath(value) : value);
        }
        return result;
    }

    private SelectionSpec buildSelection(long afterModifiedMs, long afterId, List<String> sourcePaths) {
        long modifiedSeconds = afterModifiedMs / 1000L;
        StringBuilder where = new StringBuilder("((" + MediaStore.MediaColumns.DATE_MODIFIED + " > ?) OR (" +
            MediaStore.MediaColumns.DATE_MODIFIED + " = ? AND " + MediaStore.MediaColumns._ID + " > ?))");
        List<String> args = new ArrayList<>();
        args.add(String.valueOf(modifiedSeconds));
        args.add(String.valueOf(modifiedSeconds));
        args.add(String.valueOf(afterId));
        if (!sourcePaths.isEmpty()) {
            where.append(" AND (");
            boolean modern = Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q;
            for (int index = 0; index < sourcePaths.size(); index++) {
                if (index > 0) where.append(" OR ");
                if (modern) {
                    where.append(MediaStore.MediaColumns.RELATIVE_PATH).append(" = ?");
                    args.add(normalizeRelativePath(sourcePaths.get(index)));
                } else {
                    where.append(MediaStore.MediaColumns.DATA).append(" LIKE ?");
                    args.add(sourcePaths.get(index) + File.separator + "%");
                }
            }
            where.append(")");
        }
        return new SelectionSpec(where.toString(), args.toArray(new String[0]));
    }

    private SelectionSpec buildIdSelection(long afterId, List<String> sourcePaths) {
        StringBuilder where = new StringBuilder(MediaStore.MediaColumns._ID + " > ?");
        List<String> args = new ArrayList<>();
        args.add(String.valueOf(afterId));
        appendSourcePathSelection(where, args, sourcePaths);
        return new SelectionSpec(where.toString(), args.toArray(new String[0]));
    }

    private void appendSourcePathSelection(StringBuilder where, List<String> args, List<String> sourcePaths) {
        if (sourcePaths.isEmpty()) return;
        where.append(" AND (");
        boolean modern = Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q;
        for (int index = 0; index < sourcePaths.size(); index++) {
            if (index > 0) where.append(" OR ");
            if (modern) {
                where.append(MediaStore.MediaColumns.RELATIVE_PATH).append(" = ?");
                args.add(normalizeRelativePath(sourcePaths.get(index)));
            } else {
                where.append(MediaStore.MediaColumns.DATA).append(" LIKE ?");
                args.add(sourcePaths.get(index) + File.separator + "%");
            }
        }
        where.append(")");
    }

    private String normalizeRelativePath(String value) {
        if (value == null) return "";
        String normalized = value.replace('\\', '/').replaceAll("^/+", "");
        return normalized.isEmpty() || normalized.endsWith("/") ? normalized : normalized + "/";
    }

    private String normalizeLegacyAssetPath(String filePath) {
        if (filePath == null) return "";
        String parent = new File(filePath).getParent();
        if (parent == null) return "";
        String storageRoot = Environment.getExternalStorageDirectory().getAbsolutePath();
        return parent.startsWith(storageRoot + File.separator)
            ? parent.substring(storageRoot.length() + 1)
            : lastPathSegment(parent);
    }

    private String lastPathSegment(String path) {
        String normalized = path.replace('\\', '/').replaceAll("/+$", "");
        int slash = normalized.lastIndexOf('/');
        return slash >= 0 ? normalized.substring(slash + 1) : normalized;
    }

    // SQLite's bind-variable limit is 999 on older devices; a page of assets
    // with up to four candidate names each stays well below it per query.
    private static final int COMPANION_NAME_CHUNK = 300;

    private void attachLiveCompanions(List<Asset> assets) {
        // One ContentResolver round-trip per collection for the whole page
        // instead of one per asset. Every query crosses into MediaProvider, and
        // dozens of them at each page boundary stalled the backup for seconds.
        Map<Uri, List<Asset>> pending = new LinkedHashMap<>();
        for (Asset asset : assets) {
            if (asset.mediaDirectory == null || asset.mediaDirectory.isEmpty()) continue;
            CompanionSpec spec = companionSpec(asset);
            if (spec == null) continue;
            List<Asset> group = pending.get(spec.collection);
            if (group == null) {
                group = new ArrayList<>();
                pending.put(spec.collection, group);
            }
            group.add(asset);
        }
        for (Map.Entry<Uri, List<Asset>> entry : pending.entrySet()) {
            List<Asset> group = entry.getValue();
            String kind = companionSpec(group.get(0)).kind;
            Set<String> names = new LinkedHashSet<>();
            Set<String> directories = new LinkedHashSet<>();
            for (Asset asset : group) {
                names.addAll(companionSpec(asset).names);
                directories.add(asset.mediaDirectory);
            }
            List<String> nameList = new ArrayList<>(names);
            List<String> directoryList = new ArrayList<>(directories);
            Map<String, Asset> found = new HashMap<>();
            for (int start = 0; start < nameList.size(); start += COMPANION_NAME_CHUNK) {
                found.putAll(queryAssetsByNames(entry.getKey(), kind,
                    nameList.subList(start, Math.min(nameList.size(), start + COMPANION_NAME_CHUNK)), directoryList));
            }
            for (Asset asset : group) {
                Asset companion = null;
                for (String name : companionSpec(asset).names) {
                    companion = found.get(companionKey(asset.mediaDirectory, name));
                    if (companion != null) break;
                }
                if (companion == null) continue;
                // MediaStore.DATE_TAKEN is not comparable across all vendors:
                // imported iPhone clips, cloud restores and edited files may use
                // different time zones or fallback timestamps. Same directory +
                // exact stem + a valid image/video extension pair is the stable
                // identity available here.
                asset.liveCompanion = "image".equals(asset.kind)
                    ? (isSupportedLivePairName(asset.name, companion.name) ? companion : null)
                    : (isSupportedLivePairName(companion.name, asset.name) ? companion : null);
            }
        }
    }

    private static String companionKey(String directory, String lowerName) {
        return (directory == null ? "" : directory) + "\n" + lowerName;
    }

    /** Candidate companion file names for an asset, or null when it cannot be part of a live photo. */
    private static CompanionSpec companionSpec(Asset asset) {
        String lowerName = asset.name.toLowerCase(Locale.ROOT);
        int dot = lowerName.lastIndexOf('.');
        if (dot <= 0) return null;
        String stem = lowerName.substring(0, dot);
        List<String> names = new ArrayList<>();
        Uri collection;
        String kind;
        if ("image".equals(asset.kind)) {
            if (lowerName.endsWith(".heic") || lowerName.endsWith(".heif")) {
                names.add(stem + ".mov");
            } else if (lowerName.endsWith(".jpg") || lowerName.endsWith(".jpeg")) {
                names.add(stem + ".mp4");
                names.add(stem + ".mov");
            } else {
                return null;
            }
            collection = MediaStore.Video.Media.EXTERNAL_CONTENT_URI;
            kind = "video";
        } else {
            if (lowerName.endsWith(".mp4")) {
                names.add(stem + ".jpg");
                names.add(stem + ".jpeg");
            } else if (lowerName.endsWith(".mov")) {
                names.add(stem + ".heic");
                names.add(stem + ".heif");
                names.add(stem + ".jpg");
                names.add(stem + ".jpeg");
            } else {
                return null;
            }
            collection = MediaStore.Images.Media.EXTERNAL_CONTENT_URI;
            kind = "image";
        }
        return new CompanionSpec(collection, kind, names);
    }

    static boolean isSupportedLivePairName(String imageName, String videoName) {
        if (imageName == null || videoName == null) return false;
        String lowerImage = imageName.toLowerCase(Locale.ROOT);
        String lowerVideo = videoName.toLowerCase(Locale.ROOT);
        int imageDot = lowerImage.lastIndexOf('.');
        int videoDot = lowerVideo.lastIndexOf('.');
        if (imageDot <= 0 || videoDot <= 0 ||
            !lowerImage.substring(0, imageDot).equals(lowerVideo.substring(0, videoDot))) {
            return false;
        }
        String imageExt = lowerImage.substring(imageDot);
        String videoExt = lowerVideo.substring(videoDot);
        if (".heic".equals(imageExt) || ".heif".equals(imageExt)) return ".mov".equals(videoExt);
        if (".jpg".equals(imageExt) || ".jpeg".equals(imageExt)) {
            return ".mp4".equals(videoExt) || ".mov".equals(videoExt);
        }
        return false;
    }

    /** Finds every asset named in {@code names} inside {@code directories}, keyed by {@link #companionKey}. */
    private Map<String, Asset> queryAssetsByNames(Uri collection, String kind, List<String> names, List<String> directories) {
        Map<String, Asset> result = new HashMap<>();
        if (names.isEmpty() || directories.isEmpty()) return result;
        boolean modern = Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q;
        String pathColumn = modern ? MediaStore.MediaColumns.RELATIVE_PATH : MediaStore.MediaColumns.DATA;
        String takenColumnName = "video".equals(kind)
            ? MediaStore.Video.VideoColumns.DATE_TAKEN
            : MediaStore.Images.ImageColumns.DATE_TAKEN;
        String[] projection = {
            MediaStore.MediaColumns._ID, MediaStore.MediaColumns.DISPLAY_NAME, MediaStore.MediaColumns.MIME_TYPE,
            MediaStore.MediaColumns.SIZE, MediaStore.MediaColumns.DATE_MODIFIED, takenColumnName,
            MediaStore.MediaColumns.DATE_ADDED, pathColumn
        };
        StringBuilder selection = new StringBuilder("LOWER(" + MediaStore.MediaColumns.DISPLAY_NAME + ") IN (");
        List<String> args = new ArrayList<>();
        for (int index = 0; index < names.size(); index++) {
            if (index > 0) selection.append(',');
            selection.append('?');
            args.add(names.get(index));
        }
        if (modern) {
            selection.append(") AND ").append(MediaStore.MediaColumns.RELATIVE_PATH).append(" IN (");
            for (int index = 0; index < directories.size(); index++) {
                if (index > 0) selection.append(',');
                selection.append('?');
                args.add(normalizeRelativePath(directories.get(index)));
            }
            selection.append(')');
        } else {
            selection.append(") AND (");
            for (int index = 0; index < directories.size(); index++) {
                if (index > 0) selection.append(" OR ");
                selection.append(MediaStore.MediaColumns.DATA).append(" LIKE ?");
                args.add(directories.get(index) + File.separator + "%");
            }
            selection.append(')');
        }
        try (Cursor cursor = getContext().getContentResolver().query(
            collection, projection, selection.toString(), args.toArray(new String[0]), null
        )) {
            if (cursor == null) return result;
            int idColumn = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns._ID);
            int nameColumn = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.DISPLAY_NAME);
            int mimeColumn = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.MIME_TYPE);
            int sizeColumn = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.SIZE);
            int modifiedColumn = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.DATE_MODIFIED);
            int takenColumn = cursor.getColumnIndex(takenColumnName);
            int addedColumn = cursor.getColumnIndexOrThrow(MediaStore.MediaColumns.DATE_ADDED);
            int pathIndex = cursor.getColumnIndexOrThrow(pathColumn);
            while (cursor.moveToNext()) {
                long id = cursor.getLong(idColumn);
                String rawPath = cursor.getString(pathIndex);
                String relativePath = modern ? normalizeRelativePath(rawPath) : normalizeLegacyAssetPath(rawPath);
                String directory = modern ? normalizeRelativePath(rawPath) : new File(rawPath).getParent();
                String name = cursor.getString(nameColumn);
                if (name == null) continue;
                Asset asset = new Asset(
                    id, kind, name, cursor.getString(mimeColumn), cursor.getLong(sizeColumn),
                    cursor.getLong(modifiedColumn) * 1000L,
                    chooseTakenMs(takenColumn >= 0 ? cursor.getLong(takenColumn) : 0L, cursor.getLong(addedColumn)),
                    relativePath, directory, Uri.withAppendedPath(collection, String.valueOf(id))
                );
                result.putIfAbsent(companionKey(directory, name.toLowerCase(Locale.ROOT)), asset);
            }
        } catch (SecurityException ignored) {
            // The user may grant image access but deny video access. In that
            // case the still image remains a normal backup item.
        }
        return result;
    }

    @PluginMethod
    public void exportAsset(PluginCall call) {
        mediaIo.execute(() -> {
            String uriValue = call.getString("uri");
            String requestedName = call.getString("fileName", "asset");
            if (uriValue == null) {
                call.reject("缺少图库资产 URI");
                return;
            }
            String safeName = requestedName.replaceAll("[^a-zA-Z0-9._-]", "_");
            File directory = new File(getContext().getCacheDir(), "gallery-backup");
            if (!directory.exists() && !directory.mkdirs()) {
                call.reject("无法创建临时目录");
                return;
            }
            File output = new File(directory, System.nanoTime() + "-" + safeName);
            Uri sourceUri = Uri.parse(uriValue);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                if (!originalMediaPermissionGranted()) {
                    call.reject("未授予照片位置权限，无法读取包含 GPS 的原图", "ORIGINAL_MEDIA_PERMISSION_REQUIRED");
                    return;
                }
                sourceUri = MediaStore.setRequireOriginal(sourceUri);
            }
            try (ParcelFileDescriptor descriptor = getContext().getContentResolver().openFileDescriptor(sourceUri, "r")) {
                if (descriptor == null) throw new IllegalStateException("无法打开图库原始文件");
                try (InputStream input = new FileInputStream(descriptor.getFileDescriptor());
                     FileOutputStream stream = new FileOutputStream(output)) {
                    byte[] buffer = new byte[256 * 1024];
                    int read;
                    while ((read = input.read(buffer)) != -1) stream.write(buffer, 0, read);
                }
                JSObject result = new JSObject();
                result.put("path", output.getAbsolutePath());
                call.resolve(result);
            } catch (UnsupportedOperationException | SecurityException error) {
                output.delete();
                call.reject("系统无法提供未经裁剪元数据的原始媒体文件", "ORIGINAL_MEDIA_UNAVAILABLE", error);
            } catch (Exception error) {
                output.delete();
                call.reject("导出图库文件失败", error);
            }
        });
    }

    @PluginMethod
    public void calculateAssetMd5(PluginCall call) {
        mediaIo.execute(() -> {
            String uriValue = call.getString("uri");
            if (uriValue == null) {
                call.reject("缺少图库资产 URI");
                return;
            }
            Uri sourceUri = Uri.parse(uriValue);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                if (!originalMediaPermissionGranted()) {
                    call.reject("未授予照片位置权限，无法读取原始媒体文件", "ORIGINAL_MEDIA_PERMISSION_REQUIRED");
                    return;
                }
                sourceUri = MediaStore.setRequireOriginal(sourceUri);
            }
            try (InputStream input = getContext().getContentResolver().openInputStream(sourceUri)) {
                if (input == null) throw new IllegalStateException("无法打开图库原始文件");
                MessageDigest digest = MessageDigest.getInstance("MD5");
                byte[] buffer = new byte[256 * 1024];
                int read;
                while ((read = input.read(buffer)) != -1) digest.update(buffer, 0, read);
                StringBuilder hex = new StringBuilder(32);
                for (byte value : digest.digest()) hex.append(String.format(Locale.ROOT, "%02x", value & 0xff));
                JSObject result = new JSObject();
                result.put("md5", hex.toString());
                call.resolve(result);
            } catch (Exception error) {
                call.reject("计算图库文件 MD5 失败", error);
            }
        });
    }

    @PluginMethod
    public void releaseAsset(PluginCall call) {
        String path = call.getString("path");
        try {
            File root = new File(getContext().getCacheDir(), "gallery-backup").getCanonicalFile();
            File target = new File(path == null ? "" : path).getCanonicalFile();
            if (target.getPath().startsWith(root.getPath() + File.separator)) target.delete();
            call.resolve();
        } catch (Exception error) {
            call.reject("清理临时文件失败", error);
        }
    }

    @PluginMethod
    public void getNetworkStatus(PluginCall call) {
        ConnectivityManager manager = (ConnectivityManager) getContext().getSystemService(Context.CONNECTIVITY_SERVICE);
        Network network = manager.getActiveNetwork();
        NetworkCapabilities capabilities = network == null ? null : manager.getNetworkCapabilities(network);
        JSObject result = new JSObject();
        result.put("connected", capabilities != null);
        result.put("wifi", capabilities != null && capabilities.hasTransport(NetworkCapabilities.TRANSPORT_WIFI));
        result.put("unmetered", capabilities != null && capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED));
        call.resolve(result);
    }

    private static class Asset {
        final long id, size, modifiedMs, takenMs;
        final String kind, name, mimeType, relativePath, mediaDirectory;
        final Uri uri;
        Asset liveCompanion;

        Asset(long id, String kind, String name, String mimeType, long size, long modifiedMs,
              long takenMs, String relativePath, String mediaDirectory, Uri uri) {
            this.id = id;
            this.kind = kind;
            this.name = name == null ? kind + "-" + id : name;
            this.mimeType = mimeType == null ? ("video".equals(kind) ? "video/mp4" : "image/jpeg") : mimeType;
            this.size = size;
            this.modifiedMs = modifiedMs;
            this.takenMs = takenMs;
            this.relativePath = relativePath == null ? "" : relativePath;
            this.mediaDirectory = mediaDirectory == null ? "" : mediaDirectory;
            this.uri = uri;
        }

        JSObject toJson() {
            JSObject value = new JSObject();
            value.put("id", id);
            value.put("kind", kind);
            value.put("name", name);
            value.put("mimeType", mimeType);
            value.put("size", size);
            value.put("modifiedMs", modifiedMs);
            value.put("takenMs", takenMs);
            value.put("relativePath", relativePath);
            value.put("uri", uri.toString());
            value.put("backupKey", "android:" + kind + ":" + id + ":" + modifiedMs + ":" + size);
            if (liveCompanion != null) value.put("liveCompanion", liveCompanion.toJson());
            return value;
        }
    }

    private static class SelectionSpec {
        final String where;
        final String[] args;

        SelectionSpec(String where, String[] args) {
            this.where = where;
            this.args = args;
        }
    }

    private static class CompanionSpec {
        final Uri collection;
        final String kind;
        final List<String> names;

        CompanionSpec(Uri collection, String kind, List<String> names) {
            this.collection = collection;
            this.kind = kind;
            this.names = names;
        }
    }

    private static class SourceFolder {
        final String path, name;
        long count;

        SourceFolder(String path, String name) {
            this.path = path;
            this.name = name;
        }

        JSObject toJson() {
            JSObject value = new JSObject();
            value.put("path", path);
            value.put("name", name);
            value.put("count", count);
            return value;
        }
    }
}
