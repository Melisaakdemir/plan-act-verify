# Apps under test

Both apps are built from source so that bugs can be injected. APKs are not committed.

## Why these apps

The proposal called for a note app and a to-do app from F-Droid. Fossify Notes and
Orgzly were chosen by criteria fixed before any bug was injected:

1. **Open source and buildable** with a current toolchain, so bugs can be injected.
2. **Data-saving features** (create, edit, list, count, sort), where all four bug types
   (data loss, wrong display, wrong logic, wrong navigation) can occur.
3. **Readable as text**: native Android widgets that expose meaningful text in the
   accessibility tree, because the agent reads the screen as text, not pixels.
4. **No login or network**: every run starts from the same state after clearing app data.
5. **Enough independent features** to place five functional bugs in separate features,
   so that bugs do not mask each other.

The two apps also differ in complexity: Notes has few screens (notes, checklists, tabs),
while Orgzly has notebooks, nested notes, TODO states and saved searches. Two apps and
injected bugs limit how far the results generalise; the paper lists this as a threat to
validity.

## Sources

| Name | Source | Commit | Package | Variant |
|------|--------|--------|---------|---------|
| notes | https://github.com/FossifyOrg/Notes | 737eb3d | org.fossify.notes.debug | fossDebug |
| orgzly | https://github.com/orgzly/orgzly-android | a94a7e8 | com.orgzly | fdroidDebug |

## Build (macOS, Android Studio's bundled JDK)

```bash
export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home"
export ANDROID_HOME="$HOME/Library/Android/sdk"

# Fossify Notes
git clone https://github.com/FossifyOrg/Notes.git fossify-notes && cd fossify-notes
git checkout 737eb3d
echo "sdk.dir=$ANDROID_HOME" > local.properties
./gradlew assembleFossDebug          # app/build/outputs/apk/foss/debug/*.apk
cd ..

# Orgzly needs org-java 1.3-SNAPSHOT (not published) in the local Maven repo
git clone https://github.com/orgzly/org-java.git && cd org-java && git checkout 6ec22a2
gradle jar -PcentralPortalUsername=x -PcentralPortalPassword=x   # Gradle 9.5.1
# copy build/libs/org-java.jar to ~/.m2/repository/com/orgzly/org-java/1.3-SNAPSHOT/
# as org-java-1.3-SNAPSHOT.jar, with a pom depending on joda-time 2.10.5
cd ..
git clone https://github.com/orgzly/orgzly-android.git orgzly && cd orgzly && git checkout a94a7e8
cp sample.app.properties app.properties
echo "sdk.dir=$ANDROID_HOME" > local.properties
# Gradle 8.13 does not run on JDK 25 and AGP 8.13 breaks on Gradle >= 9.6: use 9.5.1
sed -i '' 's#gradle-8.13-bin.zip#gradle-9.5.1-bin.zip#' gradle/wrapper/gradle-wrapper.properties
./gradlew assembleFdroidDebug        # app/build/outputs/apk/fdroid/debug/*.apk
```

Copy the APKs here as `<name>-clean.apk`. For `<name>-buggy.apk`, apply the patch from
`bugs/patches/` and build again:

```bash
cd fossify-notes && git apply ../plan-act-verify/bugs/patches/notes.patch && ./gradlew assembleFossDebug
cd ../orgzly && git apply ../plan-act-verify/bugs/patches/orgzly.patch && ./gradlew assembleFdroidDebug
```

## Run setup (applied identically to every configuration)

- Orgzly: `POST_NOTIFICATIONS` is pre-granted and the first-run "What's New" dialog is
  dismissed after each data reset (`config.yaml` → `grant`, `setup_clicks`).
- The emulator uses uiautomator2's invisible keyboard (no soft keyboard on screen).
- Emulator: Android Studio "Medium Phone", API 37, arm64.
