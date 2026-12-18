# Rain Bird Page

**One simple page to water your garden from any phone, tablet or wall screen at home. No app to wait for, no Home Assistant account needed, and nothing extra to install besides this.**


<p align="center"><img src="docs/screenshot.png" alt="The Rain Bird Page: a stop button, start buttons for each zone, and the schedule" width="380"></p>

## The problem

The Rain Bird app is very slow to open. Every time you open it, it first downloads and syncs the current settings to your device. That can take 90 seconds, and sometimes it fails.

**This page is instant to load.** The only thing you can't do is make changes to the programs. For that, use the Rain Bird app as usual.

## Why you'd want it

- **Anyone in the house can use it.** Partners, kids, house-sitters and guests don't need a Home Assistant account. Open the page, tap a zone, tap a time. If you want to limit who can, set a passcode.
- **Water the garden in two taps.** Pots looking dry? Tap the zone, tap 10 min. No waiting for the next program and no waiting for the Rain Bird app to sync.
- **A big red STOP button.** Sprinkler on the neighbour's car or the path? One tap stops all watering.
- **See what's happening at a glance.** What's running now, whether a rain delay is set, whether the rain sensor is wet.
- **See the plan in plain English.** Your programs and the next 7 days of watering, listed by zone name ("Back Lawn, Tue 6:00 am, 20 min") instead of "PGM A".
- **Works on anything with a browser.** Put it on the fridge tablet, a phone Home Screen, or a hallway screen.
- **Nothing else to set up.** It installs from the Marketplace like any integration, finds your zones by itself, and needs no extra apps, tokens or YAML.

## What it does

| On the page | What it does |
|---|---|
| **Water now** | One card per zone with 5, 10, 20, 30 and 60 minute buttons. Asks "are you sure?" before it starts. |
| **STOP ALL WATERING** | Stops everything that is running. |
| **Status banner** | "Watering now: Back Lawn", "Nothing watering", rain delay days, rain sensor wet. Refreshes every 10 seconds. |
| **Zone pills** | Each zone shows **on - watering** or **currently off**. |
| **Schedule** | Your controller's programs: zone, days, start time, run length. |
| **Coming up** | What is due each day for the next week, with finished runs crossed off. |

It never changes your programs. Do that in the Rain Bird app as usual.

> ## Home network only, with an optional passcode
> The page does not use a Home Assistant login. To keep it from being reachable from outside, it **refuses** every request that comes from the internet: Home Assistant Cloud (Nabu Casa) remote access, anything arriving through a reverse proxy, and any non-home address. It answers only to your home network (and Tailscale).
> **Without a passcode, anyone on your Wi-Fi can start and stop your sprinklers.** If you share your network with people you don't trust, such as guests, set one.
> It can only start the zones of your Rain Bird, for 1 to 60 minutes at a time, and cannot do anything else in Home Assistant.

## The passcode

It is off until you set it. Set it when you add the integration, or later under **Settings → Devices & services → Rain Bird Page → Configure**.

- Use at least 4 characters. Longer is harder to guess.
- Each phone or tablet asks for it once, then remembers it.
- With a passcode set, nothing is shown, started or stopped without it.
- Five wrong tries lock that device out for 5 minutes. Fifty wrong tries from all devices together lock everyone out for 5 minutes.
- If you change it, every device asks again.
- To remove it, clear the box and select **Submit**.

**What it does not do:** it is not as strong as a Home Assistant login. The page is served over plain `http`, so someone with the skills to watch traffic on your network could read the passcode. Don't reuse an important password or PIN.

## What you need

- Home Assistant 2026.10 or newer, with the **Rain Bird** integration already set up (you can already see switches like `switch.rain_bird_sprinkler_1`).
- Nothing else. It does not need AppDaemon.

## How to install it

1. In Home Assistant go to **Settings → Marketplace**. If you haven't yet, accept the Marketplace warning and connect GitHub when asked.
2. Select **Add from link** (top right), enter `MattAllington/ha-rainbird-page`, and select **Add**. Once Rain Bird Page appears in the Marketplace catalog you can just search for it instead.
3. Open **Rain Bird Page** and select **Install**.
4. Go to **Settings → Devices & services → Add integration**, choose **Rain Bird Page**, give the page a title and a passcode if you like, and select **Submit**.
5. Open the page: `http://<your Home Assistant address>:8123/rainbird`, for example `http://homeassistant.local:8123/rainbird`.

Bookmark it, or on an iPhone or iPad tap **Share → Add to Home Screen**, on Android **⋮ → Add to Home screen**.

### Installing by hand instead
Copy the `custom_components/rainbird_page` folder into your Home Assistant `config/custom_components/` folder, restart Home Assistant, then do step 4 above.

### If something isn't right
| What you see | What to do |
|---|---|
| "Home network only" / 403 | You are not on your home network, or you are going through Nabu Casa, a reverse proxy or a VPN that doesn't use a home address. Use the page on your home Wi-Fi. |
| Asks for a passcode you don't know | Whoever runs Home Assistant can see or change it under Settings → Devices & services → Rain Bird Page → Configure. |
| "Too many wrong passcodes" | Wait 5 minutes and try again. Restarting Home Assistant also clears it. |
| Page not found | Check Settings → Devices & services shows Rain Bird Page, and that the address ends with `/rainbird` (not `/rainbird/`). |
| No zones listed | The Rain Bird integration must be set up and show its zone switches. |
| "Not available" under Coming up | Your controller doesn't share its programs with Home Assistant. Zones, start and stop still work. Newer Home Assistant versions read more controllers, including ST8x models. |
| Watering won't start | The controller is busy. Wait a few seconds and tap again. |

## Things to know

- Starting a zone **cuts short whatever is already watering** (the controller only runs one zone at a time).
- **STOP** stops all watering. That is how the Rain Bird integration's turn-off works.
- If the controller is busy it may refuse a request. The page shows the message, so try again.
- The title and passcode can be changed later: Settings → Devices & services → Rain Bird Page → Configure.
- The page is served by Home Assistant itself at `/rainbird`, so it is only as available as Home Assistant is.

## Development

```
pip install -r requirements_test.txt
pytest
```

The tests run a real Home Assistant test instance. The schedule maths is in `custom_components/rainbird_page/schedule.py` and needs no Home Assistant.

## Status

Based on a page the author has run at home on two Rain Bird controllers (an ESP-Me and an ST8x-WiFi2). This integration was installed through the Marketplace on a real Home Assistant (2026.12.2) with an ESP-Me controller. Zones and programs were read correctly, the home-network-only guard refused a request arriving through Nabu Casa, and starting and stopping a zone worked on the real controller. It is also tested in Home Assistant's own test harness. It is new, so please open an issue if something doesn't work on your setup.

## Licence

MIT. Not affiliated with Rain Bird.
