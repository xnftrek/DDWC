# DDWC regression tests

One command loads the game from disk in a headless browser, plays a fixed set of seeded matches and walks every page,
then prints a pass/fail table. It exits with status 1 if anything failed.

## Install once

- Python 3.9 or newer
- Playwright for Python and its Chromium:

      pip install playwright
      python -m playwright install chromium

  To use a Chrome you already have instead, set `DDWC_CHROME=/path/to/chrome`.

Nothing else. No server, no network: the page is opened as a file, and the suite fails if it asks for anything outside
the folder.

## Run

From the repository root (the folder with `index.html`):

    python3 tests/run.py               # everything: about 8 minutes on 2 cores, less with more
    python3 tests/run.py --quick       # a smaller set: about 2½ minutes
    python3 tests/run.py --only golden,layout
    python3 tests/run.py --shots /tmp/ddwc-shots     # also save a screenshot of every page checked for layout
    python3 tests/run.py -v            # list every check, not only failures

`--jobs N` sets how many browsers run side by side (default: up to 4). `--page path/to/index.html` tests another copy.

## What it checks

| Group | What |
|---|---|
| golden | 118 seeded matches played to the end (or a time cap) by scripted players: skirmish on every map, size and strength; campaign levels 1, 3, 5, 8, 10, 13, 16, 18 and 20; tower defence at 10, 15 and 20 waves, and Siege and Endless twice each, once by a player who upgrades its Keep and Towers; plain Gauntlet at each strength; every ladder level, open and hidden; eight floors of the Endless Climb; every Warband mission with the largest band it allows, and the last with one hero. Each end state is reduced to a fingerprint of the whole match state (random generator included) and compared with `golden.json`. |
| same seed twice | The same match twice in one page gives the same fingerprint, per mode. |
| save and resume | Saved at 10%, 50% and 90%, reloaded, resumed through the menu's Resume button: the end equals the unbroken match, result card text included. Skirmish, campaign levels 1, 7, 13 and 20, tower defence, Gauntlet, a fog ladder level, a ladder level with spells on both sides, the beast, a boss that comes back, the echo, two floors of the climb, a Warband mission, and three matches in which a favour is used, and four lost ones that go on with second winds. |
| save and quit | With real taps, in the middle of a second of play: Pause, Save and quit, then Resume from the menu (after closing the game, or after a look round the menu). The label is right, the match is the same to the last field, and it ends as the unbroken one, result card included. Three moments or more per match (`RG.moments` finds them): always the thickest fight, and a building half made, a spell in the air or extra time where there is one. Skirmish, campaign levels 1, 7, 13 and 20, tower defence, ladder levels, the campaign's Gauntlet and Warband bonuses, and every Warband mission. |
| pause page | Its buttons in order; the match stands still; Help leads back and cannot lose the match; "Saved at" and "Last saved at" are true; what comes back after a normal close (that moment) and after the app is killed (the last automatic save); storage refused and storage really full: it says so, stays in the match and claims nothing; every Start button asks once before replacing a saved match, no changes nothing, yes starts. |
| every level starts | All 20 campaign levels, 5 bonuses and every ladder level, open and hidden, boot and run 30 seconds. Campaign: army limit, tier, the level's own dials, number of red Keeps, leader rule, and what a later level teaches is locked and says when it comes. Ladder: opponent, red's hero count, and each twist really applied (bridge closed, no towers, warden and champion, half health, fog hides something, first-blood check, the crossings, the hand, the boss, the clock), its words have no gaps, and the opponent plays a card. Then each twist of levels 17 to 30 is made to happen and does what its line says. Warband: each mission with one hero and with four: heroes within the mission's limit, escorts within the budget, the camps, towers and things to find in the table, no blue keep, fog on. |
| broken storage | Bad values in every `ddwc.*` game key (not the wallet's): the menu draws and the Free play (all four modes), ladder, deck, Warband mission list and band page, level select, Help and Heroes pages open without an error. |
| layout | Menu, Free play (four modes), deck page, the Warband band page, Heroes & shop, Help, level select, a level card, four result cards, the pause page in all five modes, Help in a match, the question over a saved match, and the in-match screens of skirmish, tower defence, The Gauntlet (extra time too) and The Warband (four heroes, portrait row), some with a goblin, the Keep or the Forge selected, at 1180×820, 820×1180, 744×1133 and 393×852 (a phone): no visible button under 44 px, nothing off screen, no sideways scroll; the Gauntlet's next card clear of the hand, messages clear of the small map; on the phone the command panel covers at most 35% of the screen; the menu, pause page, question and result cards need no scrolling. |
| help and leave | At every size, in skirmish, campaign, tower defence, The Gauntlet and The Warband, with real taps: Sound, Pause and Help are whole, on screen and at least 44 px; Help opens; Pause opens the pause page; one tap on Abandon match does nothing, the second drops the save and reaches a menu without Resume. |
| clarity | The level 1 hints for timber and for the attack come when they should; every level shows a hint of its own and never another level's, and none once it is won; the line before the hero joins; every row of the defeat advice; the Gauntlet's health bars show only when they should, and the side ahead is the side the result card names; a locked button says why; Help and the deck page say what the game's tables say. |
| the tour | Progress from the campaign of twelve levels maps as the table says (3, 6 and 12 wins). Each bonus opens after its level and not before; its card says what the mode is; won, or lost twice, it ends on the door with numbers from the tables, and both buttons go where they say. The menu's block of progress; the burn line only when there is a number. A level with several red Keeps ends with the last one. A skirmish holds nothing of the campaign's. On every level red's first attack sets out when the level's card says (not in the quick run). |
| favours | In a campaign level, a skirmish, The Gauntlet and The Warband: grey with nothing to spend, and a tap then changes nothing; with one to spend, a tap does what it says, `ui.supplySpent(1)` is called once, and a second tap in the match does nothing. In tower defence the button places the supply towers, each reported once. |
| second wind | In every mode and three bonuses: no wallet, it says so and opens Heroes & shop, and Back returns to the lost match; pending, the card waits and a second tap does nothing; false, or anything but true, and the card is as it was; no answer, and it says so; true, and the match goes on, with the defeat taken out of the saved progress. 1, 2, 4, 8, 16, and no sixth. None after a win or a draw. The shop's quiet line after a second defeat on a level. The Climb's unbroken run across wins, a loss, a free retry, a second wind, a floor saved and one abandoned. |
| share | The share picture: its brag line and numbers in every mode against the tables, defeats as defeats, second winds and Favours marked, the Gold lines and never a wallet's address; 1080 by 1350 with the portrait's pixels sharp; one PNG handed to the share sheet, and what happens when that is closed, refused or missing, with touch and with a mouse. |
| daily | The same date gives the same plan and, played out on two devices (one with shop levels, more hero seats and other settings), the same match for seven days in a row; no kind two days running over 400 days, also with a row taken out of `DAILY`; every name reads as one. Shop levels change nothing in a daily and apply as before elsewhere. A week with a second try, a missed day and a match that ends after midnight UTC; the streak, the thirty days, yesterday as practice that writes nothing; a second wind listed under a score without one, in every kind; no other `ddwc.*` key touched. The days are looked up in the page's own table, so removing a kind does not break the suite, and there are no golden entries for dailies. |
| ladder | Each hidden Gauntlet level is found by what its card says, not by a near miss, is announced on the result card and shows on the ladder page, also after a reload. Progress written by the build before the retune still loads whole. The Endless Climb: floors 1 to 60 are the same floor and the same match on two runs, a loss keeps the floor and a win moves up, the result card names floor and best, it opens with level 16, and nonsense in the saved progress is dropped. |
| scenery | In eight matches over all modes: painting the ground and drawing it leave the whole match state and the random stream as they were; the ground kept up to date during play has the same pixels as one painted afresh, and as the one after a save and a resume; felled trees leave stumps. An unseen red building leaves no path or shadow. Small scenery stays small. With real pixels, a soldier standing behind trees, rocks, ridges and buildings always shows at least a third of itself. |
| gauntlet art | The Gauntlet's own buildings, looks only. Every building, flag and flame is in the picture, blue and red in one shape. Each level, open and hidden, a quick match, the campaign bonus and the Climb have the towers and Keeps they should, also as remembered in the fog; your Keep grows at 6, 12, 18 and 24 levels won, and not before the next match; a resumed match looks as it did. Drawing leaves the match and its random numbers alone; the other modes use none of them. With reduced motion nothing waves. Without the picture the drawn buildings stand in and the match is the same. The picture is in the offline list. |
| base art | The main game's own buildings and mines (group `base`), looks only. Every building, mine, flag and sail is in the picture, blue and red in one shape. In every mode but The Gauntlet a building shows its own level and a Keep its tier, never past a campaign level's limit; red's buildings in the fog keep the look last seen. A puff of dust once for each building that steps up in sight. Only the mine in the middle of the map is the big one; a worked-out mine looks empty. A unit behind a building shows through at every tier; the buttons show the current look, the Keep upgrade the next one. Drawing leaves the match and its random numbers alone. With reduced motion nothing waves or turns. Without the picture the drawn buildings and mines stand in and the match is the same. The picture is in the offline list. |
| building levels | A building's own level (group `upgrades`): prices, times and bonuses written out in the test, for the main game (`BLD_UP`) and for tower defence (`TD_UP`); the Keep as the gate in both; the button, Help, the level cards and the hint; red's own upgrades; a save with an upgrade under way. Free Towers in tower defence arrive at level 1. Nobody has a level in The Gauntlet or The Warband, where camp towers on missions 5 and 6 look like level 2 and are as strong as on the others. The scripted players never upgrade, so the stored matches do not cover it. |
| siege | The fourth tower defence strength, Free play only: its numbers written out in the test, and Easy, Normal and Hard as they were; its button, in tower defence and nowhere else; each button starts its own strength; the result card and the pause page name it; the daily and the campaign's bonus never use it. |
| endless | Tower defence with no last wave: its numbers written out in the test, up to wave 10 the same as Hard, growing at every wave after that with at most 80 troops; its button, which says your best, in view without scrolling at phone and tablet size; no text says "of N"; the record is set when the Keep falls and only by a better run; the result card, the share picture and a second wind; Towers all round the Keep do not stop the waves at the gate. |
| sound | Every piece `sound.js` can make is finite, unclipped and not silent; every name leads to a sound. About forty moments (a tap on each building, orders, each card, spell and Warband event, a death, a horn) call the sound they should; a death in the fog, a selection no finger made and a second horn do not. Nothing exists before the first tap; muted or hidden, the audio is suspended and its clock stops; a thousand blows in half a second are at most 16 voices, and never the same one twice running. A match drawn and heard ends as the silent one. Volumes and choices are kept. Without `sound.js` the game plays on in silence. Whether it sounds good only a person can say. |
| music | The recordings in `music/`, played by `sound.js`, here as plain tones from a small local server so that the real files are not needed. Nothing is fetched before the first tap, nor when muted or with the slider at nothing, and nothing twice over when a file is missing; then the flute and the lute play as before. The opening hands over to the tavern; each piece goes back where `TRACK` says; the camp goes on where it was after a fight, and rests after two rounds; the Gauntlet piece ends two seconds before time on any clock. Each mode plays its own piece; red's attack is a march only once the player can see it. The closing bars replace the old flourish, and a second wind stops them. Memory holds only what the screen needs. A match with music ends as the silent one. If `music/` is there, all ten files must be. How it sounds only a person can say. |
| page errors, outside requests | Collected from every page above. Any is a failure. |

The scripted players are in `harness.js`. They use only the game's own commands; the blue side in The Gauntlet uses the
Normal opponent's logic; the Warband band (`WBB`) marches camp to camp and presses each ability when an enemy is near. The wallet, the shop and anything needing `net.js` are not tested.

## When to regenerate `golden.json`

    python3 tests/run.py --update-golden

Only after a change that is **meant** to change how matches play, and only once the rest of the suite passes:

- **Legitimate:** a deliberate balance or rules change (unit numbers, AI behaviour, a twist), a new field in the match
  state of a mode you meant to change, or a new browser version that changes the result of maths functions (then every
  golden match fails at once and nothing else does; `golden.json` records the Chromium version it was made with, and
  the run says so when it differs).
- **Not legitimate:** anything meant to leave matches alone, such as menus, screens, sound, art, a new mode or new
  ladder levels. (A new mode or level adds its own entries with `--update-golden`; check that every existing entry is
  unchanged first.) If golden matches fail after such a change, the change has leaked into the simulation. Find out why;
  don't regenerate.

With `--quick`, `--update-golden` rewrites only the matches the quick run plays. Commit `golden.json` with the change
that made it, and say in the commit why it changed.
