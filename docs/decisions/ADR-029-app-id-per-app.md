# ADR-029: one Android application id per app

Status: accepted, 11 December 2026 (Jan, M28). Supersedes ADR-021 B7.

Every phone app the factory builds now has its own application id, `dev.appfactory.` plus
its App Factory app id reduced to letters and digits. It is derived, so it needs no storage
and cannot change when the app is renamed; follow-ups keep it. Only `applicationId` changes:
the Kotlin namespace and `MainActivity` keep `dev.appfactory.factory_app`, so every app's
code layout stays the same and the launch component is `<applicationId>/dev.appfactory.
factory_app.MainActivity`. Apps built before M28 keep the shared id until their next
follow-up; installing one over another still asks first.

**The APK decides.** Before any install (a phone, the factory's emulator, the checks, the
demo) the engine reads the package from the built APK's own manifest and refuses unless it is
exactly the run's id; every package name in an `adb` command passes one strict check first,
and none is taken from Gradle text. So builder-written Gradle cannot point an install at
another app on the phone (Codex review, M28).
