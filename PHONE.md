# Check what is on your phone screen, by voice

Both versions send a screenshot to your Loupe server, so **set up the server first** (see `README.md`). To use it away from home,
deploy it to a public `https://` address. For a first try, run it on a computer on the same Wi-Fi with
`uvicorn app.main:app --host 0.0.0.0 --port 8000`, and use `http://YOUR-COMPUTER-IP:8000`.

| | Android | iPhone |
|---|---|---|
| What you say | "Is this real?" | "Hey Siri, reality check" |
| What listens | The Loupe app, while it is on | Siri |
| What it captures | Six pictures over three seconds | One screenshot |
| Turn it on | Each time, and again after locking on newer Android versions | Once |

iPhone has no version of the Android app because iOS does not let an app listen for its own phrase and look at other apps in the background.
A Siri shortcut gives the same result without an app.

## iPhone

1. Open **Shortcuts**, tap **+**, and name the shortcut **Reality check**.
2. Add the action **Take Screenshot**.
3. Add **Get Contents of URL**. Set the URL to `https://YOUR-SERVER/api/screen?format=text`, then open its options and set
   **Method** to **POST**, **Request Body** to **File**, and **File** to the **Screenshot** from step 2. If your server has an
   access key, add a header named `Authorization` with the value `Bearer YOUR-KEY`. Do not share the shortcut after that, because it contains the key.
4. Add **Speak Text**, and set the text to **Contents of URL**.
5. Optional: add **Show Notification** with **Contents of URL**, to read the answer too.
6. Run it once by tapping it, and allow what it asks for.

Then open a photo or video and say "Hey Siri, reality check". Action and setting names can differ slightly between iOS versions.

If Siri covers part of the picture, start the shortcut silently instead: **Settings > Accessibility > Touch > Back Tap**, or the Action button.

## Android (12 or newer)

### Get the app

Build it on GitHub, with no Android tools needed:

1. Put this whole folder in a GitHub repository, including the hidden `.github` folder.
2. Open **Actions > Android app > Run workflow**. You can enter your server address there.
3. When it finishes, download **loupe-android**, unzip it, and open the APK on your phone. Android asks you to allow installing it.

Or open the `android` folder in Android Studio and press Run.

### Use it

1. Open Loupe, check the server address, enter the access key if there is one, and tap **Turn Loupe on**.
2. Allow the microphone and notifications, then choose to share your **entire screen**.
3. Open any app and say "Is this real?", "Is this AI?" or "Check this video". Loupe speaks the answer and shows a notification.

**Check now** in the notification does the same without your voice.

### Good to know

- Android has no wake-word service for ordinary apps, so Loupe restarts speech recognition over and over. This uses battery, some
  phones make a small sound each time, and a loud video can drown you out. Use **Check now** when that happens.
- Speech is recognised on the phone. If the phone cannot do that offline, voice stays off instead of streaming audio to a server.
- Android asks for screen access every time you turn Loupe on, and shows an indicator while it has access. Apps cannot skip this.
- Banking, streaming and some private messages come out blank.
- The GitHub build is a test build for your own phone. Each build has a new signature, so remove the old app before installing a new one.
  Publishing on Google Play needs a signed release, a privacy policy and declarations for microphone and screen use.

## Accuracy

Checking a screen is weaker than checking the file. The original metadata is gone and the picture has been rescaled, so results from a
screen never claim high confidence. If the answer matters, check the original file or link in the web app.

## Privacy

Each check sends everything visible at that moment, not only the photo. Close private messages first. The server crops to the picture,
keeps the screenshot in memory only, and forgets it when it has answered. Use `https://` everywhere except on your own network; the Android
app refuses anything else.
