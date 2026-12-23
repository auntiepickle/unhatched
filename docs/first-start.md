# The first start

For a Hatch that has just got Unhatched, or one that moved to a new Wi-Fi. You need your phone and your Wi-Fi password.

1. **Plug the Hatch in.** Its clock shows `----`: it has no Wi-Fi yet. The ring on top already turns the light on and off.
2. **Join its own network.** In your phone's Wi-Fi settings, pick the name that starts with `hatch-rest-`. It has no
   password. If your phone says that there is no internet, stay on it. A Hatch that lost its Wi-Fi needs about two minutes
   until this network appears. Not there after that? Unplug the Hatch and plug it in again: the network opens only once each
   time it starts.
3. **Pick your Wi-Fi.** A page opens by itself; if not, open `http://192.168.4.1`. Take a screenshot: the name on it is your
   Hatch's address. Tap your home Wi-Fi, type its password, tap Connect.
4. **Look at the clock.** When it shows a time, the Hatch is on your Wi-Fi. The hour can still be wrong. Is the
   `hatch-rest-` network still there after two minutes? Then the password was wrong, or your Wi-Fi is 5 GHz only: the Hatch
   needs 2.4 GHz. Start again at step 2.
5. **Open the Hatch's page.** With your phone back on your own Wi-Fi, open `http://hatch-rest-1a2b3c.local`, with your
   Hatch's name. Tap "Set the Hatch's clock to ...". Then add the page to your home screen (iPhone: Share, Add to Home
   Screen. Android: the menu, Add to Home screen).

The address does not open? Look in your router's list of devices for the name that starts with `hatch-rest-` and open the
number beside it, like `http://192.168.1.20`. Versions up to 0.1.1-alpha.5 call their network `Hatch-Rest Fallback`.
