adb shell svc wifi disable; adb shell svc data disable
adb logcat -c
./gradlew --no-daemon --continue :app:testDebugUnitTest :app:connectedDebugAndroidTest; code=$?
adb logcat -d | grep -E "ESSAI|AndroidRuntime|GlanceAppWidget|RemoteViews|AppWidgetHostView" | head -80
for n in aujourdhui hier demain retour loin; do adb pull /data/local/tmp/$n.png /tmp/$n.png && { echo "DEBUT_$n"; base64 -w0 /tmp/$n.png; echo; echo "FIN_$n"; }; done
exit $code
