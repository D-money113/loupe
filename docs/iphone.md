# Loupe on iPhone and iPad

There are two parts, and you can use either one. Both need a [Loupe server](server.md).

1. **The Loupe web app**, for checking photos and videos you have saved. It gets its own icon.
2. **A Siri shortcut**, for checking what is on your screen by voice.

There is no App Store version. Apple does not let an app listen for its own phrase and look at other apps in the background, and
apps outside the App Store cannot be downloaded in most countries. The shortcut gives you the voice check without one.

## 1. Add the web app

1. Open your server's address in **Safari**.
2. Tap the **Share** button, then **Add to Home Screen**, then **Add**.
3. Open **Loupe** from your Home Screen, and enter your access key if your server has one.

Now tap **Choose a photo or video** to check something from your photo library.

## 2. Make the Siri shortcut

1. Open the **Shortcuts** app, tap **+**, and name the shortcut **Reality check**.
2. Add the action **Take Screenshot**.
3. Add the action **Get Contents of URL**, and set the URL to your server's address followed by `/api/screen?format=text`, such as:

   ```
   https://your-server.example.com/api/screen?format=text
   ```

4. Open that action's options and set:
   - **Method**: POST
   - **Headers**: if your server has an access key, add one with the name `Authorization` and the value `Bearer`, a space, and your key
   - **Request Body**: File
   - **File**: the **Screenshot** from step 2
5. Add the action **Speak Text**, and set it to **Contents of URL**.
6. Optional: add **Show Notification** with **Contents of URL**, so you can read the answer too.
7. Run it once by tapping it, and allow everything it asks for.

Then open any photo or video and say **"Hey Siri, reality check"**.

Names can differ slightly between iOS versions.

## Good to know

- **Do not share the finished shortcut** if you put your access key in it. Anyone who has it could use your server.
- **If Siri covers the picture**, start it silently: go to **Settings > Accessibility > Touch > Back Tap** and pick the shortcut. On
  phones with an Action button, you can assign it there instead.
- **Close private messages first.** Each check sends your whole screen to your server, which crops to the picture and does not save it.
- **Videos are judged from one moment**, because a shortcut takes a single screenshot. For a better answer, save the video and check
  it in the web app.

## If something goes wrong

The shortcut speaks the problem out loud.

| You hear or see | Fix |
|---|---|
| "The access key is missing or wrong" | Check the header. The value needs the word `Bearer`, one space, then the key |
| "No screenshot arrived" | Set **Request Body** to **File**, and choose the screenshot |
| "I couldn't find a photo or video on the screen" | Make the picture larger and try again |
| It cannot connect | Check the address, and that it starts with `https://` |
