# Loupe on Android

Say "Is this real?" while looking at any photo or video, in any app. Needs **Android 12 or newer** and a
[Loupe server](server.md).

## Install

1. On your phone, download [**loupe.apk**](https://github.com/D-money113/loupe/releases/latest/download/loupe.apk).
2. Open the file. Android will ask you to allow installs from your browser or file app. Allow it, go back, and tap **Install**.
   This is normal for apps that do not come from Google Play.
3. Open **Loupe** and enter your server's address, and its access key if it has one.

## Use it

1. Tap **Turn Loupe on**.
2. Allow the microphone and notifications, and choose to share your **entire screen**.
3. Open any app. When you see a photo or video, say one of these:
   - "Is this real?"
   - "Is this AI?"
   - "Check this video"
4. Loupe looks at the screen for three seconds, then speaks the answer and shows a notification.

Prefer not to talk? Pull down the notifications and tap **Check now**. To stop, tap **Turn off**.

## Good to know

- **You turn it on each time.** Android asks for screen access for every session, and newer versions end it when the phone locks.
- **Close private messages first.** Each check sends your whole screen to your server, which crops to the picture and does not save it.
- **It uses battery while on**, because it keeps listening. Your speech is recognised on the phone and is not sent anywhere.
- **Some apps come out blank**, such as banking and streaming apps, because they block screen capture.

## If something goes wrong

| Problem | Fix |
|---|---|
| It does not react to your voice | A loud video can drown you out. Use **Check now**. Or download English (US) for offline speech recognition in your phone's settings |
| "Voice is not available on this phone" | The phone has no offline speech recognition. **Check now** still works |
| "The server could not be reached" | Check the address. It must start with `https://`, unless the server is on your own Wi-Fi |
| "The access key is missing or wrong" | Turn Loupe off, retype the key, and turn it on again |
| "I couldn't find a photo or video" | Make the picture larger on the screen |
| A new version will not install | Remove the old app first, then install again and re-enter your address and key |

You can also use Loupe without the app: open your server's address in Chrome, and choose **Add to Home screen** in the menu.

To check a download, compare its SHA-256 with `loupe.apk.sha256` on the
[release page](https://github.com/D-money113/loupe/releases/latest).
