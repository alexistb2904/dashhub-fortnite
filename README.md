# Fortnite for DashHub

Follow your Fortnite match on a phone, a tablet or a Nest Hub next to your PC: players left, storm and time. You also get today's item shop, the current map, the game's news and your stats. No account, no key, no player name to enter.

![The item shop, a live match with 46 players left, a bundle, the news, a player's stats and the map on a DashHub screen](screenshots/overview.png)

![A bundle open in full screen, with its price, what it contains and when it leaves the shop](screenshots/offer.png)

## Widgets

| Widget | What it does |
|---|---|
| Live match | The mode, the players left, what the storm is doing and how long you've been playing. On a creative island, how many players are in. |
| Item shop | Everything on sale, sorted by section, with prices and the time left before the shop resets. |
| Shop showcase | One item at a time, in large. |
| Fortnite map | The current island, with or without place names. Tap it to open it in full screen and zoom in. |
| Fortnite news | The stories shown in the game's Battle Royale news. |
| Fortnite stats | Wins, K/D, win rate, matches, eliminations, hours played and your last matches, for today, the last 7 days or everything recorded. |

The item shop and the showcase can show everything, today's new items, the ones on their last day, bundles, outfits or Jam Tracks. In the shop, buttons at the top switch between them. Tap an item to see what it contains and when it leaves the shop.

For buttons and automations, `fortnite_match` follows the match: `fortnite_match.left` is the number of players left, `fortnite_match.state` is `off`, `lobby`, `joined`, `playing` or `ended`, and `fortnite_match.phase` is `warmup`, `bus`, `landing`, `forming`, `holding` or `shrinking`. Your lights can turn purple when the storm closes in.

The extension also gives `fortnite.offers`, `fortnite.new` and `fortnite.leaving` (how many items are in the shop, new today and leaving today), and `fortnite_stats.all.wins` and its neighbours. Replace `all` with `today` or `week`, and `wins` with `kd`, `win_rate`, `matches`, `kills` or `minutes`.

## Set it up

Turn on **Fortnite** under **Extensions**, then add its widgets to a page. There is nothing to enter.

The stats come from the replays Fortnite records on your PC. If the widget stays empty, turn on the recording of replays in Fortnite's settings and play a Battle Royale match.

## Good to know

- The shop, the map and the news come from [Fortnite-API](https://fortnite-api.com), a community service that Epic Games doesn't run. DashHub sends it no key and nothing about you or your account, only the language it wants. If the service stops, these widgets do too.
- The stats count the Battle Royale matches recorded on this PC. Matches played on a console or before the oldest replay Fortnite kept are missing, and so are creative islands. All modes are counted together.
- Fortnite deletes its old replays. DashHub keeps the result of each match it has read, so your totals keep growing.
- K/D is your eliminations divided by the matches you didn't win, so it can differ a little from the one in the game.
- The extension speaks the 16 languages of DashHub. Names and descriptions follow too when Fortnite-API has them, and stay in English otherwise.
- The shop resets at midnight UTC. DashHub reads the new one just after, and Fortnite-API can take a few minutes to have it.
- The live match comes from the text log Fortnite writes on your PC. DashHub only reads that file. It never touches the game or its memory, and nothing from it leaves your network.
- It doesn't matter which language Fortnite is in. The name of the mode is shown the way the game writes it.
- The live match and the stats need Fortnite and DashHub on the same Windows PC, so they can't follow a match on a console, a phone or in the cloud.
- Fortnite updates the number of players left every 10 to 60 seconds, so it can be a little behind the game. The log has no health, ammo or storm timer, and no elimination count you could trust.
- An update of Fortnite can change this log and stop the live match until the extension is updated.
- The extension doesn't show when the season ends, because Fortnite-API doesn't give the date.

## Development

`python test_fortnite.py` runs the tests against a fake Fortnite-API. It needs the Python environment of DashHub, and expects the DashHub source next to this folder's parent, or its path in `DASHHUB_SRC`.

This is a community extension, not made or endorsed by Epic Games. Fortnite and the pictures in the screenshots belong to Epic Games and their owners. The match and the stats in the screenshot are made up.
