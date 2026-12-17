"""Builds site/sports.ics: a self-updating sports calendar.

Runs every day on GitHub Actions. Every run rebuilds the whole file from the
sources below, so times that get set, new games, playoff matchups, this week's
Top 25 games and tennis draws all show up on their own.

THE RULES live in the section right below. Change them there.
"""

import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from calendar_lib import (CENTRAL, Event, central_date, fetch_json, fetch_text,
                          parse_espn_date, parse_ics, parse_ics_datetime, write_ics)

# =============================================================== THE RULES

CALENDAR_NAME = "Sports"

# TCU teams, read from TCU's own calendar feeds (gofrogs.com sport ids).
TCU_SPORTS = {
    "TCU Football": 3,
    "TCU Basketball": 5,   # men's
    "TCU Baseball": 1,
}
SKIP_EXHIBITIONS = True

# Pro teams: every regular-season, play-in and playoff game.
# (ESPN league path, team id, hours, local TV used when no national channel is listed)
PRO_TEAMS = {
    "Rockets": ("basketball/nba", 10, 2.5, "League Pass"),
    "Texans": ("football/nfl", 34, 3.5, ""),
    "Astros": ("baseball/mlb", 18, 3.0, "Space City Home Network (local)"),
}

# NBA regular season, beyond the Rockets:
# every game between these pairs of teams (ESPN team ids),
NBA_RIVALRIES = [
    (25, 24),   # Thunder - Spurs
    (24, 18),   # Spurs - Knicks
    (20, 2),    # 76ers - Celtics
    (18, 20),   # Knicks - 76ers
    (2, 18),    # Celtics - Knicks
    (13, 2),    # Lakers - Celtics
]
# Early-season matchups: every game between any two of these teams, but only
# through November 16 (from Nov 17 the top-6 seed rule takes over).
NBA_EARLY_GROUP = [
    25, 24, 7, 16, 13,              # Thunder, Spurs, Nuggets, Timberwolves, Lakers
    18, 20, 2, 8, 5, 14, 28,        # Knicks, 76ers, Celtics, Pistons, Cavaliers, Heat, Raptors
]
NBA_EARLY_GROUP_UNTIL = (11, 16)   # (month, day), last day included; top-8 seeds take over Nov 17
# Injury rules (regular season only). A game comes off the calendar when, for
# EITHER team, a Tier 1 star is out, or that team's Tier 2 threshold is met.
# "Out" = listed Out or Doubtful (Questionable or better counts as playing),
# re-checked every run, so a game comes back if a player is upgraded.
# These beat every other NBA rule except: Rockets games, the NBA Cup
# semifinals and final, and Spurs games in Austin are always kept. Names are matched to the team's ESPN
# roster each run; a listed player who isn't on that roster any more doesn't
# count, and a "check the NBA injury lists" warning goes on the calendar.
# Tier 1: team id -> stars (any one out takes the game off)
NBA_TIER1 = {
    18: ["Jalen Brunson"],                         # Knicks
    2: ["Jayson Tatum"],                           # Celtics
    8: ["Cade Cunningham"],                        # Pistons
    5: ["Donovan Mitchell"],                       # Cavaliers
    14: ["Giannis Antetokounmpo"],                 # Heat
    28: ["Kawhi Leonard"],                         # Raptors
    1: ["Jalen Johnson"],                          # Hawks
    11: ["Tyrese Haliburton"],                     # Pacers
    4: ["Caleb Wilson"],                           # Bulls
    25: ["Shai Gilgeous-Alexander"],               # Thunder
    24: ["Victor Wembanyama"],                     # Spurs
    7: ["Nikola Jokic", "Jamal Murray"],           # Nuggets
    13: ["Luka Doncic"],                           # Lakers
    9: ["Stephen Curry"],                          # Warriors
    21: ["Devin Booker"],                          # Suns
    6: ["Cooper Flagg"],                           # Mavericks
}
# Tier 2: team id -> (how many out takes the game off, core players)
NBA_TIER2 = {
    14: (2, ["Bam Adebayo", "Davion Mitchell"]),                                          # Heat
    18: (2, ["Karl-Anthony Towns", "OG Anunoby", "Mikal Bridges", "Josh Hart"]),                      # Knicks
    20: (3, ["Joel Embiid", "LeBron James", "Jaylen Brown", "Tyrese Maxey", "VJ Edgecombe"]),  # 76ers
    2: (2, ["Paul George", "Derrick White", "Payton Pritchard"]),                        # Celtics
    8: (2, ["Jalen Duren", "Ausar Thompson", "Duncan Robinson", "Daniss Jenkins"]),                                           # Pistons
    5: (2, ["James Harden", "Evan Mobley", "Jarrett Allen", "Peyton Watson"]),           # Cavaliers
    19: (2, ["Paolo Banchero", "Franz Wagner", "Desmond Bane"]),                         # Magic
    11: (2, ["Pascal Siakam", "Ivica Zubac", "Andrew Nembhard"]),                        # Pacers
    30: (2, ["Kon Knueppel", "Brandon Miller", "Naz Reid"]),                             # Hornets
    27: (2, ["Anthony Davis", "AJ Dybantsa", "Trae Young", "Kyshawn George"]),                             # Wizards
    25: (2, ["Jalen Williams", "Chet Holmgren"]),                                        # Thunder
    24: (2, ["De'Aaron Fox", "Dylan Harper", "Stephon Castle"]),                         # Spurs
    13: (2, ["Austin Reaves", "Walker Kessler"]),                                        # Lakers
    9: (2, ["Draymond Green", "Jimmy Butler", "Yaxel Lendeborg", "Brandin Podziemski"]),                                          # Warriors
    26: (2, ["Keyonte George", "Darryn Peterson", "Jaren Jackson Jr.", "Lauri Markkanen"]),  # Jazz
    12: (2, ["Darius Garland", "Brandon Ingram", "Keaton Wagler", "Aaron Gordon"]),      # Clippers
    23: (2, ["Domantas Sabonis", "Darius Acuff"]),                                       # Kings
    6: (2, ["Kyrie Irving", "Daniel Gafford", "PJ Washington", "Dereck Lively II"]),     # Mavericks
    29: (2, ["Cameron Boozer", "Cedric Coward", "Zach Edey", "Ty Jerome"]),              # Grizzlies
    17: (2, ["Trey Murphy III", "Julius Randle", "Mikel Brown Jr.", "Egor Demin"]),   # Nets
    3: (3, ["Zion Williamson", "Michael Porter Jr.", "Herbert Jones", "Jeremiah Fears", "Derik Queen",
            "Saddiq Bey"]),  # Pelicans
    15: (2, ["Tyler Herro", "Myles Turner", "Brayden Burries"]),                         # Bucks
    1: (3, ["CJ McCollum", "Aaron Wiggins", "Onyeka Okongwu", "Dyson Daniels",
            "Nickeil Alexander-Walker"]),                                                 # Hawks
    4: (2, ["Norman Powell", "Josh Giddey", "Matas Buzelis"]),                           # Bulls
    21: (2, ["Dillon Brooks", "Dejounte Murray", "Miles Bridges"]),                          # Suns
    28: (2, ["Scottie Barnes", "RJ Barrett", "Collin Murray-Boyles"]),                   # Raptors
}
# Team overrides on top of the tiers.
# Extra "comes off" groups: if EVERY player in a group is out, the game comes off
# (in addition to the team's Tier 1 / Tier 2 rules).
NBA_ALSO_OFF = {
    20: [["Tyrese Maxey", "Jaylen Brown"]],   # 76ers: both Maxey and Brown out
}
# Star-and-depth rules that REPLACE a team's Tier 1 / Tier 2:
# team id -> (star, core pair, bench, bench needed when the star is out,
#             bench needed when the star plays but both core are out)
#   star out:                   stays only if both core play AND that many bench play
#   star plays, both core out:  stays only if that many bench play
#   (with no core pair, the two bench numbers are simply for star out / star playing)
NBA_STAR_DEPTH = {
    25: ("Shai Gilgeous-Alexander", ["Jalen Williams", "Chet Holmgren"],
         ["Alex Caruso", "Cason Wallace", "Ajay Mitchell", "Isaiah Hartenstein", "Jared McCain",
          "Aday Mara"], 3, 4),                                                       # Thunder
    # Trail Blazers (no core pair): Avdija out, 4 of these 5 must play; Avdija playing, 3 of 5
    22: ("Deni Avdija", [], ["Damian Lillard", "Jrue Holiday", "Ja Morant", "Donovan Clingan",
                             "Toumani Camara"], 4, 3),
    # Timberwolves (no core pair): Edwards out, 3 of these 4 must play; Edwards playing, 2 of 4
    16: ("Anthony Edwards", [], ["LaMelo Ball", "Rudy Gobert", "Jaden McDaniels", "Ayo Dosunmu"], 3, 2),
}
# Return games: the player's first regular-season game AT the host's arena that he
# actually plays in. If he's listed Out for it (or didn't play), the next visit counts,
# even if that's next season. Day-To-Day/Questionable gets a "(questionable)" tag.
NBA_RETURN_SEASONS = (2027, 2028)   # the 2026-27 season, carrying over into 2027-28 if needed
# (ESPN athlete id, name, visiting team id, host team id, label)
NBA_RETURN_GAMES = [
    (1966, "LeBron", 20, 13, "LeBron's return to L.A."),           # 76ers @ Lakers
    (6450, "Kawhi", 28, 12, "Kawhi's return to L.A."),             # Raptors @ Clippers
    (3032977, "Giannis", 14, 15, "Giannis's return to Milwaukee"), # Heat @ Bucks
    (4279888, "Ja", 22, 29, "Ja's return to Memphis"),             # Trail Blazers @ Grizzlies
    (4277905, "Trae", 27, 1, "Trae's return to Atlanta"),          # Wizards @ Hawks
    (4432816, "LaMelo", 16, 30, "LaMelo's return to Charlotte"),   # Timberwolves @ Hornets
]
# Every game a player's team plays at a former team's arena, as long as the player is
# still on that team (checked every run) and isn't listed Out for that game.
# (ESPN athlete id, name, team id, host team id, label)
NBA_STAR_VISITS = [
    (3945274, "Luka", 13, 6, "Luka in Dallas"),   # Lakers @ Mavericks while Luka is a Laker
]
# and every game between two teams that are currently top-8 seeds in their
# conference (re-checked every run as standings change), from
# November 17 to the end of the regular season. Only games in the
# NBA_SEED_WINDOW_DAYS after the later of today and Nov 17 are added, so
# far-off games don't come and go while the standings move.
# ((month, day) the tier starts, top N seeds)
NBA_SEED_TIERS = [((11, 17), 8)]
NBA_SEED_WINDOW_DAYS = 28
# Seeds shown on NBA titles, all season: #1-8.
NBA_SEED_DISPLAY_TIERS = [((7, 1), 8)]
NBA_TOP_SEEDS = max(n for _, n in NBA_SEED_TIERS)
NBA_CHRISTMAS = True   # every Christmas Day game
NBA_LOCAL_TV = "League Pass"
# Every game a team plays at this arena: (team id, arena name contains, label for the title)
NBA_VENUE_GAMES = [
    ("24", "Moody Center", "Austin"),   # Spurs home games in Austin
]
NBA_OPENING_NIGHT = True   # every game on the first day of the regular season
# NBA Cup knockout rounds to include (ESPN labels).
NBA_CUP_ROUNDS = {"NBA Cup - Quarterfinals": "NBA Cup Quarterfinal", "NBA Cup - Semifinals": "NBA Cup Semifinal",
                  "NBA Cup Championship": "NBA Cup Final"}

# TV shown in place of the location. Out-of-market services are left out.
SKIP_TV = ("MLB.TV", "NBA League Pass", "NHL.TV", "NFL+", "Fandango",
           "Universo", "Tele", "ESPN Deportes")   # Spanish-language duplicates of soccer games

# NFL: games not played on Sunday (Thursday, Monday, Saturday, holidays),
# an all-day "NFL Week N" banner on each Sunday, and all playoff games.
NFL_NON_SUNDAY_GAMES = True
NFL_WEEK_BANNERS = True
NFL_PLAYOFFS = True
NFL_SUNDAY_NIGHT = True       # the Sunday night game (NBC), listed like any prime-time game
NFL_INTERNATIONAL = True      # every game played outside the U.S. (its own TV window)
# Every regular-season game between these teams. (ESPN team ids)
NFL_RIVALRIES = [(9, 3)]      # Packers - Bears
# Every regular-season game between two teams that are top-N playoff seeds in their
# conference going into the week. Seeds show as "#1A" (AFC) / "#5N" (NFC). They're
# set once a week on Tuesday (after Monday Night Football) and kept through Monday,
# saved next to the calendar as nfl_seeds.json so every run that week uses them.
NFL_TOP_SEEDS = 7
NFL_SEEDS_FROM_WEEK = 6   # no seeds (or seed matchups) in weeks 1-5
SITE_URL = "https://travishelms1994.github.io/Sports-Calendar"

# NBA and NHL: every play-in and playoff game, added as they're scheduled.
NBA_PLAYOFFS = True
NHL_PLAYOFFS = True

# Top 25 matchups: every remaining regular-season game where BOTH teams are in the
# current AP Top 25. Re-checked every run, so it follows each new poll.
CFB_TOP25_MATCHUPS = True
CBB_TOP25_MATCHUPS = True   # men's college basketball; starts once the season's first AP poll is out
# Men's college basketball in March: every NCAA tournament game, and these conferences'
# tournament games from the quarterfinals on, with matchups and times as they're set.
MARCH_MADNESS_GAMES = True
# Early-season tournaments: ESPN name -> label. Semifinals and final of each
# (Players Era runs two events, the Eight and the Sixteen, each with its own).
EARLY_TOURNAMENTS = {"Maui Invitational": "Maui Invitational", "Players Era": "Players Era"}
CBB_CONF_TOURNAMENTS = ("ACC", "Big 12", "Big East", "SEC", "Big Ten")
CBB_CONF_ROUNDS = ("Quarterfinal", "Semifinal", "Final")
COLLEGE_FOOTBALL_PLAYOFF = True
# Non-CFP bowl games where BOTH teams are Power Four (Notre Dame counts), a Texas
# Group of Five school, a currently ranked team, or one of BOWL_EXTRA_TEAMS.
# (ESPN conference ids: ACC 1, Big 12 4, Big Ten 5, SEC 8).
P4_BOWLS = True
P4_CONFERENCES = ("1", "4", "5", "8")
P4_EXTRA_TEAMS = ("87",)   # Notre Dame (independent) counts as Power Four
BOWL_EXTRA_TEAMS = [204, 265, 68, 349, 2426, 2655, 235]   # Oregon State, Washington State, Boise State,
                                                         # Army, Navy, Tulane, Memphis
# Any ranked Texas FBS school (Power Four, TCU or Group of Five) vs a Power Four opponent.
RANKED_TEXAS_VS_P4 = True
# Regular-season games between two Power Four teams played on any day but Saturday
# (Thursday/Friday nights, Black Friday, etc.), plus an all-day
# "College Football Week N" banner on each Saturday.
P4_NON_SATURDAY = True
CFB_WEEK_BANNERS = True

# College games always included, ranked or not (ESPN team ids). TCU's own games
# come from TCU's feed, so TCU is left out here.
TEXAS_P4 = [2641, 2567, 239, 248, 245, 251]   # Texas Tech, SMU, Baylor, Houston, Texas A&M, Texas
CFB_RIVALRIES = [
    (251, 245),    # Texas - Texas A&M
    (130, 194),    # Michigan - Ohio State
    (349, 2426),   # Army - Navy
    (12, 9),       # Arizona - Arizona State
    (254, 252),    # Utah - BYU
    (2305, 2306),  # Kansas - Kansas State
    (277, 221),    # West Virginia - Pitt
    (2294, 66),    # Iowa - Iowa State
    (251, 201),    # Texas - Oklahoma
    (99, 145),     # LSU - Ole Miss
    (145, 344),    # Ole Miss - Mississippi State
    (251, 8),      # Texas - Arkansas
    (333, 2),      # Alabama - Auburn
    (2, 61),       # Auburn - Georgia
    (238, 2633),   # Vanderbilt - Tennessee
    (96, 97),      # Kentucky - Louisville
    (2579, 228),   # South Carolina - Clemson
    (61, 57),      # Georgia - Florida
    (59, 61),      # Georgia Tech - Georgia
    (52, 57),      # Florida State - Florida
    (57, 2390),    # Florida - Miami
    (135, 275),    # Minnesota - Wisconsin
    (130, 127),    # Michigan - Michigan State
    (77, 356),     # Northwestern - Illinois
    (2509, 84),    # Purdue - Indiana
    (158, 2294),   # Nebraska - Iowa
    (2294, 135),   # Iowa - Minnesota
    (213, 194),    # Penn State - Ohio State
    (2483, 264),   # Oregon - Washington
    (30, 26),      # USC - UCLA
    (24, 25),      # Stanford - Cal
    (264, 265),    # Washington - Washington State
    (2483, 204),   # Oregon - Oregon State
    (87, 30),      # Notre Dame - USC
    (258, 259),    # Virginia - Virginia Tech
    (150, 153),    # Duke - North Carolina
    (152, 153),    # NC State - North Carolina
    (333, 2633),   # Alabama - Tennessee
    (333, 99),     # Alabama - LSU
    (52, 2390),    # Florida State - Miami
    (142, 2305),   # Missouri - Kansas
    (275, 2294),   # Wisconsin - Iowa
    (201, 197),    # Oklahoma - Oklahoma State
    (259, 277),    # Virginia Tech - West Virginia
    (8, 99),       # Arkansas - LSU
    (2306, 66),    # Kansas State - Iowa State
    (228, 52),     # Clemson - Florida State
    (245, 99),     # Texas A&M - LSU
    (127, 87),     # Michigan State - Notre Dame (Megaphone Trophy)
    (2509, 87),    # Purdue - Notre Dame (Shillelagh Trophy)
    (2132, 97),    # Cincinnati - Louisville (Keg of Nails)
    (213, 221),    # Penn State - Pittsburgh
    (38, 158),     # Colorado - Nebraska
    (201, 158),    # Oklahoma - Nebraska
    (153, 258),    # North Carolina - Virginia (South's Oldest Rivalry)
] + [(a, b) for i, a in enumerate(TEXAS_P4) for b in TEXAS_P4[i + 1:]]   # Texas P4 vs each other

# Texas Power Four vs Power Four schools in bordering states, ranked or not.
BORDER_P4 = [201, 197, 8, 99]   # Oklahoma, Oklahoma State, Arkansas, LSU
CFB_RIVALRIES += [(a, b) for a in TEXAS_P4 for b in BORDER_P4]
# Texas Group of Five schools (used by the bowl and ranked-Texas-vs-Power-Four rules).
TEXAS_G6 = [249, 242, 2534, 326, 2638, 2636]   # North Texas, Rice, Sam Houston, Texas State, UTEP, UTSA

# Big program matchups: every regular-season game between any two of these schools.
CFB_BIG_PROGRAMS = [
    87,    # Notre Dame
    228,   # Clemson
    52,    # Florida State
    2390,  # Miami
    2483,  # Oregon
    30,    # USC
    130,   # Michigan
    194,   # Ohio State
    213,   # Penn State
    84,    # Indiana
    201,   # Oklahoma
    251,   # Texas
    245,   # Texas A&M
    99,    # LSU
    333,   # Alabama
    2,     # Auburn
    61,    # Georgia
    57,    # Florida
    2633,  # Tennessee
]
CFB_RIVALRIES += [(a, b) for i, a in enumerate(CFB_BIG_PROGRAMS) for b in CFB_BIG_PROGRAMS[i + 1:]]
CBB_RIVALRIES = [
    (150, 153),    # Duke - North Carolina
    (96, 97),      # Kentucky - Louisville
    (2509, 84),    # Purdue - Indiana
    (130, 127),    # Michigan - Michigan State
    (2305, 2306),  # Kansas - Kansas State
    (142, 2305),   # Missouri - Kansas
    (2294, 66),    # Iowa - Iowa State
    (12, 9),       # Arizona - Arizona State
    (30, 26),      # USC - UCLA
    (152, 153),    # NC State - North Carolina
    (277, 221),    # West Virginia - Pitt
    (254, 252),    # Utah - BYU
    (251, 245),    # Texas - Texas A&M
    (258, 259),    # Virginia - Virginia Tech
    (130, 194),    # Michigan - Ohio State
    (333, 2),      # Alabama - Auburn
    (145, 344),    # Ole Miss - Mississippi State
    (201, 197),    # Oklahoma - Oklahoma State
    (238, 2633),   # Vanderbilt - Tennessee
    (251, 201),    # Texas - Oklahoma
    (52, 57),      # Florida State - Florida
    (77, 356),     # Northwestern - Illinois
    (183, 46),     # Syracuse - Georgetown
    (41, 183),     # UConn - Syracuse
    (41, 2599),    # UConn - St. John's
    (41, 222),     # UConn - Villanova
    (41, 2507),    # UConn - Providence
    (2132, 2752),  # Cincinnati - Xavier
    (97, 2132),    # Louisville - Cincinnati
    (12, 26),      # Arizona - UCLA
    (96, 2633),    # Kentucky - Tennessee
    (356, 84),     # Illinois - Indiana
    (275, 269),    # Wisconsin - Marquette
    (2250, 2608),  # Gonzaga - Saint Mary's
    (156, 158),    # Creighton - Nebraska
    (2483, 264),   # Oregon - Washington
    (135, 275),    # Minnesota - Wisconsin
    (264, 2250),   # Washington - Gonzaga
    (25, 24),      # Cal - Stanford
    (222, 46),     # Villanova - Georgetown
    (96, 8),       # Kentucky - Arkansas
    (2086, 2509),  # Butler - Purdue
    (2086, 84),    # Butler - Indiana
    (2086, 87),    # Butler - Notre Dame
    (87, 2509),    # Notre Dame - Purdue
    (87, 84),      # Notre Dame - Indiana
    (2599, 2550),  # St. John's - Seton Hall
    # Football rivalries carried over to basketball
    (99, 145),     # LSU - Ole Miss
    (251, 8),      # Texas - Arkansas
    (2, 61),       # Auburn - Georgia
    (2579, 228),   # South Carolina - Clemson
    (61, 57),      # Georgia - Florida
    (59, 61),      # Georgia Tech - Georgia
    (57, 2390),    # Florida - Miami
    (158, 2294),   # Nebraska - Iowa
    (2294, 135),   # Iowa - Minnesota
    (264, 265),    # Washington - Washington State
    (2483, 204),   # Oregon - Oregon State
    (333, 2633),   # Alabama - Tennessee
    (52, 2390),    # Florida State - Miami
    (275, 2294),   # Wisconsin - Iowa
    (259, 277),    # Virginia Tech - West Virginia
    (8, 99),       # Arkansas - LSU
    (2306, 66),    # Kansas State - Iowa State
    (245, 99),     # Texas A&M - LSU
    (213, 221),    # Penn State - Pittsburgh
    (38, 158),     # Colorado - Nebraska
    (356, 142),    # Illinois - Missouri (Braggin' Rights)
    (269, 156),    # Marquette - Creighton
    (2086, 2752),  # Butler - Xavier
    (150, 152),    # Duke - NC State
    (153, 258),    # North Carolina - Virginia
    (97, 235),     # Louisville - Memphis
    (150, 120),    # Duke - Maryland
] + [(a, b) for i, a in enumerate(TEXAS_P4) for b in TEXAS_P4[i + 1:]]   # Texas P4 vs each other


def _all_pairs(teams):
    return [(a, b) for i, a in enumerate(teams) for b in teams[i + 1:]]


# Rivalry groups: every game between any two teams in a group counts as a rivalry.
CBB_RIVALRY_GROUPS = [
    [2168, 2752, 2132, 194],    # Ohio: Dayton, Xavier, Cincinnati, Ohio State
    [235, 238, 2633],           # Tennessee: Memphis, Vanderbilt, Tennessee
]
for _group in CBB_RIVALRY_GROUPS:
    CBB_RIVALRIES += _all_pairs(_group)
# Big programs: every game between two of them, and every game where one plays a
# team in the current AP Top 25. North Carolina, Duke, Kentucky, Kansas, UConn, UCLA,
# Michigan State, Villanova, Indiana, Louisville, Arizona, Gonzaga, Syracuse, Florida, Michigan
CBB_BIG_PROGRAMS = [153, 150, 96, 2305, 41, 26, 127, 222, 84, 97, 12, 2250, 183, 57, 130]
CBB_RIVALRIES += _all_pairs(CBB_BIG_PROGRAMS)
# FBS conference title games (all ten conferences), always included.
CFB_TITLE_GAMES = True   # every FBS conference title game (ESPN note ends in "Championship")

# U.S. national teams: every men's Gold Cup game, men's Nations League Finals games
# (semifinal, final, 3rd place), and every women's World Cup game.
# (ESPN league, first day to check, last day, rounds or None = all, ESPN team id)
USMNT_ID, USWNT_ID = "660", "2765"
USMNT_TOURNAMENTS = {
    "Gold Cup": ("concacaf.gold", (6, 1), (7, 20), None, USMNT_ID),
    "Nations League Finals": ("concacaf.nations.league", (3, 10), (4, 5),
                              ("semifinals", "final", "3rd-place-match"), USMNT_ID),
    "Women's World Cup": ("fifa.wwc", (6, 15), (8, 25), None, USWNT_ID),
}

# European soccer (ESPN team ids). All rules apply on any day of the week.
# Per league: emoji category, "show_rank" = table spots shown as #N in titles (even if
# only one team is that high), "top_matchup" = league games between two teams
# this high in the table (None = rule off), and "tv" shown until the exact channel is
# listed (about two weeks out).
SOCCER_LEAGUES = {
    "eng.1": {"category": "England", "show_rank": 5, "top_matchup": 5, "tv": "NBC · USA · Peacock"},
    "esp.1": {"category": "Spain", "show_rank": 5, "top_matchup": None, "tv": "ESPN+"},
    "fra.1": {"category": "France", "show_rank": 3, "top_matchup": None, "tv": "beIN Sports"},
    "ita.1": {"category": "Italy", "show_rank": 4, "top_matchup": None, "tv": "Paramount+"},
    "ger.1": {"category": "Germany", "show_rank": 4, "top_matchup": None, "tv": "Peacock"},
}
UCL_TV = "CBS · Paramount+"
# Club names to show differently from ESPN's short names.
SOCCER_NAMES = {"Spurs": "Tottenham", "Milan": "AC Milan"}
# Groups of clubs: every game between any two clubs in a group. (No friendlies.)
# (name, team ids, category, only this competition or None = any)
SOCCER_GROUPS = [
    ("Big Six vs Big Six", ("359", "363", "364", "382", "360", "367"),   # ARS CHE LIV MCI MUN TOT
     "England", "eng.1"),
    ("Barcelona / Atlético / Real Madrid", ("83", "1068", "86"), "Spain", None),
    ("Juventus / Inter / Milan", ("111", "110", "103"), "Italy", None),
    ("Bayern vs Dortmund", ("132", "124"), "Germany", None),
]
# Champions League big clubs (all the clubs above plus PSG): league-phase games between
# any two of them, and knockout playoff-round games involving any one of them.
UCL_BIG_CLUBS = {t for g in SOCCER_GROUPS for t in g[1]} | {"160"}   # 160 = PSG
# Champions League: every weekend game, plus every game from these rounds on.
UCL_KNOCKOUT_ROUNDS = ("round-of-16", "quarterfinals", "semifinals", "final")
# Cup finals, only if played on a weekend. ESPN league: (name, category)
CUP_FINALS = {
    "eng.fa": ("FA Cup", "England"),
    "esp.copa_del_rey": ("Copa del Rey", "Spain"),
    "ger.dfb_pokal": ("DFB-Pokal", "Germany"),
    "ita.coppa_italia": ("Coppa Italia", "Italy"),
    "fra.coupe_de_france": ("Coupe de France", "France"),
}

# College baseball: every Super Regional and College World Series game.
COLLEGE_BASEBALL_POSTSEASON = True

# MLB postseason: every game (Wild Card, Division Series, LCS, World Series).
MLB_PLAYOFFS = True
MLB_ROUND_NAMES = {"ALWC": "AL Wild Card", "NLWC": "NL Wild Card"}

# Golf: all-day banners for these events (read from ESPN's golf calendar).
# ESPN label: (title, TV)
GOLF_EVENTS = {
    "THE PLAYERS Championship": ("The Players Championship", "Golf Channel Thu-Fri, NBC Sat-Sun, Peacock"),
    "Masters Tournament": ("Masters", "ESPN Thu-Fri, CBS Sat-Sun"),
    "PGA Championship": ("PGA Championship", "ESPN Thu-Fri, CBS Sat-Sun"),
    "U.S. Open": ("U.S. Open (Golf)", "USA Thu-Fri, NBC Sat-Sun, Peacock"),
    "The Open": ("The Open Championship", "USA Thu-Fri, NBC Sat-Sun, Peacock"),
    "The Open Championship": ("The Open Championship", "USA Thu-Fri, NBC Sat-Sun, Peacock"),
    "Ryder Cup": ("Ryder Cup", "USA, NBC, Peacock"),
}

# Tennis: all-day banners for each Grand Slam from the first day of the men's
# round of 16 through the men's final, plus men's singles matches from those
# rounds. ESPN doesn't publish future Slam dates, so ADD NEXT YEAR'S DATES HERE
# once they're announced. (name, first day of men's R16, men's final, TV)
TENNIS_ROUNDS = ("Round 4", "Quarterfinal", "Semifinal", "Final")
TENNIS_DRAW = "Men's Singles"
TENNIS_SLAMS = [
    ("Australian Open", date(2027, 1, 24), date(2027, 1, 31), "ESPN, ESPN2, ESPN+"),
    ("French Open", date(2027, 5, 30), date(2027, 6, 6), "TNT, truTV, HBO Max"),
    ("Wimbledon", date(2027, 7, 4), date(2027, 7, 11), "ESPN, ESPN2, ESPN+"),
    ("US Open (Tennis)", date(2027, 9, 5), date(2027, 9, 12), "ESPN, ESPN2, ESPN+"),
]

# Triple Crown horse races. Post time in Eastern time (hour, minute), or None while
# it's not announced (shows as "post time TBA"). UPDATE EACH YEAR.
# (race, date, post time ET, place, TV)
HORSE_RACES = [
    ("Kentucky Derby", date(2027, 5, 1), None, "Churchill Downs, Louisville", "NBC · Peacock"),
    ("Preakness Stakes", date(2027, 5, 23), None, "Pimlico, Baltimore", "NBC · Peacock"),
    ("Belmont Stakes", date(2027, 6, 5), None, "Belmont Park, Elmont, NY", "Fox"),
]

# UFC: numbered cards (UFC 333, UFC 334...) with at least one title fight,
# interim titles included. Fight Nights are left out. The event starts at the
# estimated main event time (main card start + this many hours).
UFC_TITLE_CARDS = True
UFC_MAIN_EVENT_DELAY_HOURS = 2
UFC_TV = "Paramount+"   # used when ESPN lists no channel
UFC_DAYS_AHEAD = 180

# Other fixed all-day banners. ADD NEXT SEASON'S DATES HERE once they're announced.
# (name, first day, last day, notes)
# College Football Playoff rankings shows on ESPN, Central time (start, minutes, title).
# Verified on FBSchedules' and NCAA.com's 2026 release schedules. UPDATE EACH SEASON.
CFP_SHOWS = [
    (datetime(2026, 11, 17, 20, 0), 30, "CFP Rankings Show"),
    (datetime(2026, 11, 24, 18, 30), 30, "CFP Rankings Show"),
    (datetime(2026, 12, 1, 18, 0), 30, "CFP Rankings Show"),
    (datetime(2026, 12, 6, 11, 0), 180, "CFP Selection Show (final rankings, 12-team bracket)"),
]

OTHER_BANNERS = [
    # Soccer 2027
    ("Gold Cup", date(2027, 6, 17), date(2027, 7, 11), "CONCACAF Gold Cup"),
    # Drafts 2027
    ("NFL Draft Round 1", date(2027, 4, 29), None, "National Mall, Washington, D.C."),
    ("NFL Draft Rounds 2-3", date(2027, 4, 30), None, "National Mall, Washington, D.C."),
    ("NFL Draft Rounds 4-7", date(2027, 5, 1), None, "National Mall, Washington, D.C."),
    # NBA All-Star Game 2027 (NBC, Peacock; start time not announced yet). Verified on
    # NBA.com key dates and NBC Sports' 2026-27 schedule.
    ("NBA All-Star Game (time TBA)", date(2027, 2, 21), None, "Mortgage Matchup Center, Phoenix"),
    ("NBA Draft Round 1 (date not yet confirmed)", date(2027, 6, 24), None, ""),
    ("NBA Draft Round 2 (date not yet confirmed)", date(2027, 6, 25), None, ""),
    # March Madness 2027 (men's)
    ("March Madness: First Four", date(2027, 3, 16), date(2027, 3, 17), "Dayton, OH"),
    ("March Madness: Round of 64", date(2027, 3, 18), date(2027, 3, 19), ""),
    ("March Madness: Round of 32", date(2027, 3, 20), date(2027, 3, 21), ""),
    ("March Madness: Sweet 16", date(2027, 3, 25), date(2027, 3, 26), ""),
    ("March Madness: Elite 8", date(2027, 3, 27), date(2027, 3, 28), ""),
    ("March Madness: Final Four", date(2027, 4, 3), date(2027, 4, 3), "Ford Field, Detroit"),
    ("March Madness: National Championship", date(2027, 4, 5), date(2027, 4, 5), "Ford Field, Detroit"),
    # Men's conference tournaments 2027: quarterfinals, semifinals, final
    ("Big 12 Tournament: Quarterfinals", date(2027, 3, 11), None, "T-Mobile Center, Kansas City"),
    ("Big 12 Tournament: Semifinals", date(2027, 3, 12), None, "T-Mobile Center, Kansas City"),
    ("Big 12 Tournament: Championship", date(2027, 3, 13), None, "T-Mobile Center, Kansas City"),
    ("ACC Tournament: Quarterfinals", date(2027, 3, 11), None, "First Horizon Coliseum, Greensboro"),
    ("ACC Tournament: Semifinals", date(2027, 3, 12), None, "First Horizon Coliseum, Greensboro"),
    ("ACC Tournament: Championship", date(2027, 3, 13), None, "First Horizon Coliseum, Greensboro"),
    ("Big East Tournament: Quarterfinals", date(2027, 3, 11), None, "Madison Square Garden, New York"),
    ("Big East Tournament: Semifinals", date(2027, 3, 12), None, "Madison Square Garden, New York"),
    ("Big East Tournament: Championship", date(2027, 3, 13), None, "Madison Square Garden, New York"),
    ("SEC Tournament: Quarterfinals", date(2027, 3, 12), None, "Bridgestone Arena, Nashville"),
    ("SEC Tournament: Semifinals", date(2027, 3, 13), None, "Bridgestone Arena, Nashville"),
    ("SEC Tournament: Championship", date(2027, 3, 14), None, "Bridgestone Arena, Nashville"),
    ("Big Ten Tournament: Quarterfinals", date(2027, 3, 12), None, "Gainbridge Fieldhouse, Indianapolis"),
    ("Big Ten Tournament: Semifinals", date(2027, 3, 13), None, "Gainbridge Fieldhouse, Indianapolis"),
    ("Big Ten Tournament: Championship", date(2027, 3, 14), None, "Gainbridge Fieldhouse, Indianapolis"),
]

# Kickoff times announced (e.g. on a team's X account) before ESPN has them.
# Used only while ESPN still says "time TBA"; once ESPN posts a time, ESPN's
# wins and the entry does nothing (old entries can be deleted any time).
# Only add a time after checking it independently (FBSchedules TV selections, or the
# school/conference announcement); never on word of mouth alone.
# (ESPN game id, local start, TV or "" to leave TV as is, where it was announced)
# College football games ESPN still has as "time TBA" get their kickoff time and TV
# from FBSchedules' weekly "TV selections" page when it already lists them
# (FBSchedules usually posts times before ESPN does). ESPN's time wins once posted.
FBSCHEDULES_TIMES = True
FBSCHEDULES_DAYS_AHEAD = 14
# A game with only a narrow kickoff window on FBSchedules ("3-4:15pm", "7 or 7:30pm")
# is held at the start of the window, marked "(est.)", until the real time is posted.
# Wider either/or slots ("3:30 or 7:30pm") stay "time TBA".
FBSCHEDULES_WINDOW_MINUTES = 90

TIME_OVERRIDES = [
    ("401858505", datetime(2026, 10, 31, 12, 30, tzinfo=ZoneInfo("America/Los_Angeles")), "Peacock",
     "Northwestern @ Oregon, verified on FBSchedules Oct 31 TV selections (3:30 ET) and OregonLive/SI, 10/19"),
]

# Emoji at the front of each event title, by category.
EMOJI = {
    "TCU Football": "\U0001F438\U0001F3C8",     # frog + ball
    "TCU Basketball": "\U0001F438\U0001F3C0",
    "TCU Baseball": "\U0001F438⚾",
    "Rockets": "\U0001F680",            # rocket
    "Texans": "\U0001F402",             # bull
    "Astros": "⭐",                 # star
    "NFL": "\U0001F3C8",                # football
    "NBA": "\U0001F3C0",                # basketball
    "Top 25": "\U0001F393\U0001F3C8",   # graduation cap = college
    "Conference Title": "\U0001F393\U0001F3C8",
    "Bowl": "\U0001F393\U0001F3C8",
    "CFP": "\U0001F393\U0001F3C6",      # graduation cap + trophy
    "NFL Playoffs": "\U0001F3C8\U0001F3C5",    # ball + medal = pro playoffs
    "MLB Playoffs": "⚾\U0001F3C5",
    "NBA Playoffs": "\U0001F3C0\U0001F3C5",
    "NHL Playoffs": "\U0001F3D2\U0001F3C5",    # hockey stick + medal
    "CBB Top 25": "\U0001F393\U0001F3C0",
    "Conf Tournament": "\U0001F393\U0001F3C0",
    "March Madness": "\U0001F393\U0001F3C0",
    "College Baseball": "\U0001F393⚾",   # graduation cap + baseball
    "USMNT": "⚽\U0001F1FA\U0001F1F8",     # soccer ball + US flag
    # European soccer: country flag + ball
    "England": "\U0001F3F4\U000E0067\U000E0062\U000E0065\U000E006E\U000E0067\U000E007F⚽",
    "Spain": "\U0001F1EA\U0001F1F8⚽",
    "France": "\U0001F1EB\U0001F1F7⚽",
    "Italy": "\U0001F1EE\U0001F1F9⚽",
    "Germany": "\U0001F1E9\U0001F1EA⚽",
    "Champions League": "\U0001F3C6⚽",
    "Horse Racing": "\U0001F40E",   # horse
    "UFC": "\U0001F94A\U0001F3C6",      # boxing glove + trophy
    "Golf": "⛳",                   # flag in hole
    "Tennis": "\U0001F3BE",             # tennis
    "Olympics": "\U0001F3C5",           # medal
}

# Roll-off: everything from earlier days is removed at the first update after
# midnight Central (1:30 AM), so today's games, finished or not, stay up all day.
# A multi-day banner stays until midnight after its last day.
# KEEP_PAST_DAYS only sets how far back the score feeds are read.
KEEP_PAST_DAYS = 1

# =============================================================== sources

ESPN = "https://site.api.espn.com/apis/site/v2/sports"
# TCU's ESPN ids (football/basketball, baseball); its games come from TCU's own feed
TCU_ESPN_IDS = ("2628", "198")
NOW = datetime.now(timezone.utc)
TODAY = central_date(NOW)


def tcu_games():
    events = []
    for label, sport_id in TCU_SPORTS.items():
        url = f"https://gofrogs.com/calendar.ashx/calendar.ics?sport_id={sport_id}"
        for raw in parse_ics(fetch_text(url)):
            summary = raw.get("SUMMARY", "")
            if SKIP_EXHIBITIONS and re.search(r"\(Exh\.?\)|Exhibition|Scrimmage", summary, re.I):
                continue
            # "[W] TCU Men's Basketball vs Lindenwood" -> "TCU Basketball vs Lindenwood"
            summary = re.sub(r"^\[[WLT]\]\s*", "", summary)
            opponent = re.sub(r"^TCU [^v@]*?(?=\b(vs|at)\b)", "", summary).strip()
            # "vs Kansas - Haunting at The Carter": promo name goes in the notes
            opponent, _, promo = opponent.partition(" - ")
            title = tcu_ranked_title(label, opponent)   # the emoji shows the sport
            start = parse_ics_datetime(raw["DTSTART"])
            if not isinstance(start, datetime):
                title += " (time TBA)"
            # Lines after the first are the result, TV, streaming links and radio
            lines = [l.strip() for l in raw.get("DESCRIPTION", "").split("\n")[1:]]
            tv = [l[3:].strip() for l in lines if l.startswith("TV:")]
            radio = [l for l in lines if l.startswith("Radio:")]
            notes = [promo, raw.get("LOCATION", "").strip()] + radio
            events.append(Event(
                uid=f"tcu-{raw.get('UID', title + str(start))}",
                title=title,
                start=start,
                location=tv_label(tv),
                description="\n".join(n for n in notes if n),
                url=raw.get("URL", "").replace("&amp;", "&"),
                duration_hours=3.5 if "Football" in label else 3.0 if "Baseball" in label else 2.5,
                categories=[label],
            ))
    return events


_TEAM_IDS = {}


def team_id_by_name(league, name):
    """ESPN team id for a school name like "Texas Tech" or "Kansas State"."""
    if league not in _TEAM_IDS:
        lookup = {}
        for t in fetch_json(f"{ESPN}/{league}/teams?limit=1000")["sports"][0]["leagues"][0]["teams"]:
            t = t["team"]
            for key in (t.get("location"), t.get("shortDisplayName"), t.get("displayName"), t.get("abbreviation")):
                if key:
                    lookup.setdefault(key.lower(), t["id"])
        _TEAM_IDS[league] = lookup
    return _TEAM_IDS[league].get(name.strip().lower())


_CBB_RANKS = None


def cbb_ranks():
    """{team id: rank} from this season's men's basketball AP poll (empty until it's out)."""
    global _CBB_RANKS
    if _CBB_RANKS is None:
        season = TODAY.year + 1 if TODAY.month >= 7 else TODAY.year
        polls = fetch_json(f"{ESPN}/basketball/mens-college-basketball/rankings").get("rankings", [])
        ap = next((p for p in polls if p.get("name") == "AP Top 25"), None)
        _CBB_RANKS = {}
        if ap and (ap.get("season") or {}).get("year") == season:
            _CBB_RANKS = {r["team"]["id"]: r["current"] for r in ap.get("ranks", []) if r.get("current", 99) <= 25}
    return _CBB_RANKS


_BASEBALL_RANKS = None
BASEBALL_RANK_SOURCE = "not loaded"


def _norm(name):
    return re.sub(r"[^a-z0-9 ]", "", name.lower().replace("&", " and ")).strip()


def baseball_ranks():
    """{normalized school name: rank} from the latest D1Baseball Top 25, read from
    Wikipedia's "<year> NCAA Division I baseball rankings" page (D1Baseball's own site
    blocks automated requests). Empty until that season's page and preseason poll exist."""
    global _BASEBALL_RANKS, BASEBALL_RANK_SOURCE
    if _BASEBALL_RANKS is not None:
        return _BASEBALL_RANKS
    _BASEBALL_RANKS = {}
    year = TODAY.year + 1 if TODAY.month >= 7 else TODAY.year
    page = f"{year}_NCAA_Division_I_baseball_rankings"
    api = "https://en.wikipedia.org/w/api.php?format=json&action=parse&page=" + page
    try:
        sections = fetch_json(api + "&prop=sections", retries=2).get("parse", {}).get("sections", [])
        index = next((x["index"] for x in sections if "D1Baseball" in x.get("line", "")), None)
        if index is None:
            BASEBALL_RANK_SOURCE = f"no D1Baseball poll yet for {year}"
            return _BASEBALL_RANKS
        html = fetch_json(api + f"&prop=text&section={index}", retries=2)["parse"]["text"]["*"]
    except (RuntimeError, KeyError, ValueError):
        BASEBALL_RANK_SOURCE = f"no D1Baseball poll yet for {year}"
        return _BASEBALL_RANKS
    cell = lambda c: re.sub(r"\s+", " ", re.sub(r"<[^>]+>|&#91;.*?&#93;", " ", c)).strip()
    rows = [[cell(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, re.S)]
            for r in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S)]
    ranked = [r for r in rows if r and re.fullmatch(r"\d+\.", r[0])]
    if not ranked:
        return _BASEBALL_RANKS
    # Latest week = rightmost column that has a team in it
    latest = max(i for i in range(1, len(ranked[0])) if any(i < len(r) and r[i] and not re.fullmatch(r"\d+\.", r[i]) for r in ranked))
    header = next((r for r in rows if r and r[0] == "" and len(r) > latest), [])
    for r in ranked:
        if latest < len(r) and r[latest]:
            team = re.sub(r"\s*\(.*?\)\s*$", "", r[latest])
            _BASEBALL_RANKS[_norm(team)] = int(r[0].rstrip("."))
    BASEBALL_RANK_SOURCE = f"D1Baseball {header[latest] if header else ''}".strip()
    return _BASEBALL_RANKS


def tcu_ranked_title(label, opponent):
    """ "TCU at #8 Texas Tech" / "#12 TCU vs Baylor": rankings on both teams for football
    (this week's AP/CFP), basketball (AP) and baseball (D1Baseball Top 25)."""
    if label == "TCU Baseball":
        found = re.match(r"(vs\.?|at)\s+(?:No\.\s*\d+\s+|#\d+\s+)?(.*)", opponent)
        if not found:
            return f"TCU {opponent}"
        ranks = baseball_ranks()
        tag = lambda n: f"#{ranks[_norm(n)]} " if _norm(n) in ranks else ""
        name = found.group(2).strip()
        return f"{tag('TCU')}TCU {found.group(1)} {tag(name)}{name}"
    if label not in ("TCU Football", "TCU Basketball"):
        return f"TCU {opponent}"
    league, ranks = (("football/college-football", cfb_ranks()) if label == "TCU Football"
                     else ("basketball/mens-college-basketball", cbb_ranks()))
    found = re.match(r"(vs\.?|at)\s+(?:No\.\s*\d+\s+|#\d+\s+)?(.*)", opponent)
    if not found:
        return f"TCU {opponent}"
    where, name = found.group(1), found.group(2).strip()

    def tag(team_id):
        r = ranks.get(str(team_id)) if team_id else None
        return f"#{r} " if r else ""

    return f"{tag('2628')}TCU {where} {tag(team_id_by_name(league, name))}{name}"


def tv_label(channels):
    """What goes in the event's location line: "📺 ESPN · ESPN+" or "📺 TV TBA"."""
    channels = [c for c in dict.fromkeys(channels) if c and c not in SKIP_TV]
    return "\U0001F4FA " + (" · ".join(channels) if channels else "TV TBA")


def espn_tv(comp, local_tv=""):
    """National channels for an ESPN game. When there are none, the team's
    local channel (e.g. Space City Home Network for the Rockets and Astros)."""
    national = []
    for b in (comp.get("geoBroadcasts") or []) + (comp.get("broadcasts") or []):
        market = b.get("market")
        market = (market.get("type") if isinstance(market, dict) else market) or ""
        kind = b.get("type")
        kind = (kind.get("shortName") if isinstance(kind, dict) else kind) or ""
        if market.lower() != "national" or kind.lower() == "radio":
            continue
        national += b.get("names") or [((b.get("media") or {}).get("shortName"))]
    national = [c for c in national if c and c not in SKIP_TV]
    if national:
        return tv_label(national)
    return tv_label([local_tv] if local_tv else [])


def _team_name(competitor):
    team = competitor.get("team") or {}
    name = team.get("shortDisplayName") or team.get("displayName") or "TBD"
    return "TBD" if "TBD" in name else name


def _matchup(comp, rank=False, use_location=False):
    teams = {c.get("homeAway"): c for c in comp.get("competitors", [])}
    away, home = teams.get("away", {}), teams.get("home", {})

    def name(c):
        n = (c.get("team") or {}).get("location") if use_location else None
        n = n or _team_name(c)
        r = (c.get("curatedRank") or {}).get("current", 99)
        return f"#{r} {n}" if rank and r <= 25 else n

    sep = "vs" if comp.get("neutralSite") else "@"
    return f"{name(away)} {sep} {name(home)}", away, home


def _teams_unknown(matchup):
    return matchup in ("TBD @ TBD", "TBD vs TBD")


def time_unset(ev):
    """Whether an ESPN game has no real start time yet. ESPN sometimes marks a
    college football game's midnight-Eastern placeholder as a real time while it's
    mid-update, so that counts as unset too."""
    if ev["competitions"][0].get("timeValid", True) is False:
        return True
    if any("college-football" in (link.get("href") or "") for link in ev.get("links") or []):
        return parse_espn_date(ev["date"]).astimezone(ZoneInfo("America/New_York")).strftime("%H:%M") == "00:00"
    return False


def game_day(ev):
    """The Central-time day of an ESPN game. Games without a set time are stored
    at midnight Eastern / 11 PM Central the night before, so shift those forward."""
    start = parse_espn_date(ev["date"])
    if time_unset(ev):
        start += timedelta(hours=6)
    return central_date(start)


def espn_event(ev, league, title=None, hours=3.0, category="", rank=False, use_location=False,
               local_tv=""):
    """Turns an ESPN event (from a schedule or scoreboard) into a calendar Event.
    The TV channel goes where the location usually shows; the venue goes in the notes."""
    comp = ev["competitions"][0]
    matchup = _matchup(comp, rank, use_location)[0]
    title = title or matchup
    status = comp.get("status") or ev.get("status") or {}
    state = (status.get("type") or {}).get("name", "")
    if state in ("STATUS_POSTPONED", "STATUS_CANCELED"):
        title += " (Postponed)" if state == "STATUS_POSTPONED" else " (Canceled)"

    start = parse_espn_date(ev["date"])
    if time_unset(ev):
        start = game_day(ev)
        title += " (time TBA)"

    venue = comp.get("venue") or {}
    addr = venue.get("address") or {}
    where = ", ".join(x for x in (venue.get("fullName"), addr.get("city"), addr.get("state")) if x)

    event = Event(
        uid=f"espn-{league.replace('/', '-')}-{ev['id']}",
        title=title,
        start=start,
        location=espn_tv(comp, local_tv),
        description=where,
        duration_hours=hours,
        categories=[category] if category else [],
    )
    # kept for rules that look at who's playing (e.g. NBA injury rules)
    event.team_ids = [str((c.get("team") or {}).get("id")) for c in comp.get("competitors", [])]
    event.day = game_day(ev)
    return event


def _note(comp):
    return " ".join(n.get("headline", "") for n in comp.get("notes") or []).strip()


def pro_team_games():
    events = []
    for name, (league, team_id, hours, local_tv) in PRO_TEAMS.items():
        # Ask for this season and next, so the calendar rolls into new seasons on its own.
        for season in (TODAY.year, TODAY.year + 1):
            season_types = (2, 3, 5) if league.endswith("nba") else (2, 3)  # 5 = NBA play-in
            for season_type in season_types:
                url = f"{ESPN}/{league}/teams/{team_id}/schedule?season={season}&seasontype={season_type}"
                try:
                    data = fetch_json(url)
                except RuntimeError:
                    if season == TODAY.year + 1 or season_type != 2:
                        continue  # next season or playoffs not published yet
                    raise
                for ev in data.get("events", []):
                    note = _note(ev["competitions"][0])
                    title = None
                    if note and (season_type in (3, 5) or "Cup" in note):
                        matchup = nba_seeded_matchup(ev) if league.endswith("nba") and season_type == 2 else espn_matchup_title(ev)
                        title = f"{matchup} ({note})"
                    elif league.endswith("nba") and season_type == 2:
                        title = nba_seeded_matchup(ev)   # with seeds from Dec 1
                    elif league == "football/nfl" and season_type == 2:
                        title = nfl_title(ev)   # with playoff seeds
                    # Games at a special arena (e.g. Spurs in Austin) get the city tag here too
                    arena = (ev["competitions"][0].get("venue") or {}).get("fullName") or ""
                    place = next((p for _, a, p in NBA_VENUE_GAMES if a in arena), None) if league.endswith("nba") else None
                    if place:
                        title = f"{title or espn_matchup_title(ev)} ({place})"
                    events.append(espn_event(ev, league, title, hours, name, local_tv=local_tv))
    return events


def espn_matchup_title(ev):
    return _matchup(ev["competitions"][0])[0]


def nfl_season():
    return TODAY.year if TODAY.month >= 3 else TODAY.year - 1


_NFL_SEEDS = None
NFL_SEED_SOURCE = "not loaded"
NFL_SEED_WEEK = None


def nfl_seeds():
    """{team id: "#1A"} for the current top playoff seeds (A = AFC, N = NFC).
    Read from ESPN's playoff standings page, which applies every NFL tiebreaker
    (the standings data feed doesn't always); falls back to the feed if needed."""
    global _NFL_SEEDS, NFL_SEED_SOURCE, NFL_SEED_WEEK
    if _NFL_SEEDS is not None:
        return _NFL_SEEDS
    # The NFL week runs Tuesday-Monday; reuse this week's saved seeds if there are any.
    NFL_SEED_WEEK = str(TODAY - timedelta(days=(TODAY.weekday() - 1) % 7))
    try:
        saved = fetch_json(f"{SITE_URL}/nfl_seeds.json", retries=1)
        if saved.get("week_of") == NFL_SEED_WEEK and saved.get("seeds"):
            _NFL_SEEDS = saved["seeds"]
            NFL_SEED_SOURCE = f"ESPN playoff standings as of {saved.get('as_of', NFL_SEED_WEEK)}"
            return _NFL_SEEDS
    except (RuntimeError, ValueError):
        pass  # no saved seeds yet: fetch this week's
    _NFL_SEEDS = {}
    try:
        # ESPN's "playoff" standings table (the one behind its playoff standings page,
        # with every tiebreaker applied). Conference groups: 8 = AFC, 7 = NFC.
        for group, letter in ((8, "A"), (7, "N")):
            table = fetch_json("https://sports.core.api.espn.com/v2/sports/football/leagues/nfl/"
                               f"seasons/{nfl_season()}/types/2/groups/{group}/standings/1?lang=en")
            for row in table.get("standings", []):
                team_id = row["team"]["$ref"].split("/teams/")[1].split("?")[0]
                stats = (row.get("records") or [{}])[0].get("stats", [])
                seed = next((s.get("value") for s in stats if s.get("name") == "playoffSeed"), None)
                if seed and int(seed) <= NFL_TOP_SEEDS:
                    _NFL_SEEDS[team_id] = f"#{int(seed)}{letter}"
        if len(_NFL_SEEDS) != 2 * NFL_TOP_SEEDS:
            raise ValueError(f"only {len(_NFL_SEEDS)} seeds")
        NFL_SEED_SOURCE = f"ESPN playoff standings as of {TODAY}"
    except (ValueError, KeyError, TypeError, RuntimeError) as e:
        _NFL_SEEDS = {}
        NFL_SEED_SOURCE = "ESPN standings feed (backup)"
        print(f"NFL seeds: playoff standings unavailable ({e}); using standings feed")
        data = fetch_json(f"https://site.api.espn.com/apis/v2/sports/football/nfl/standings?season={nfl_season()}")
        for conf in data.get("children", []):
            letter = "A" if conf.get("abbreviation") == "AFC" else "N"
            for row in (conf.get("standings") or {}).get("entries", []):
                seed = next((s.get("value") for s in row.get("stats", []) if s.get("name") == "playoffSeed"), None)
                if seed and int(seed) <= NFL_TOP_SEEDS:
                    _NFL_SEEDS[row["team"]["id"]] = f"#{int(seed)}{letter}"
    return _NFL_SEEDS


def nfl_week_seeds(week):
    """This week's seeds, or none before NFL_SEEDS_FROM_WEEK."""
    return nfl_seeds() if (week or 0) >= NFL_SEEDS_FROM_WEEK else {}


def nfl_title(ev, week=None):
    """ "#1A Chiefs @ #5N Eagles": seeds shown for current top-seed teams (week 6 on)."""
    week = week or (ev.get("week") or {}).get("number")
    seeds = nfl_week_seeds(week)
    comp = ev["competitions"][0]
    teams = {c.get("homeAway"): c for c in comp.get("competitors", [])}

    def name(c):
        tid = (c.get("team") or {}).get("id")
        return f"{seeds[tid]} {_team_name(c)}" if tid in seeds else _team_name(c)

    sep = "vs" if comp.get("neutralSite") else "@"
    return f"{name(teams.get('away', {}))} {sep} {name(teams.get('home', {}))}"


def nfl_games():
    events = []
    season = nfl_season()
    rivalries = {frozenset((str(a), str(b))) for a, b in NFL_RIVALRIES}
    if NFL_NON_SUNDAY_GAMES or NFL_WEEK_BANNERS:
        for week in range(1, 19):
            seeds = nfl_week_seeds(week)
            data = fetch_json(f"{ESPN}/football/nfl/scoreboard?seasontype=2&week={week}&dates={season}")
            sundays = set()
            for ev in data.get("events", []):
                day = game_day(ev)
                comp = ev["competitions"][0]
                ids = frozenset((c.get("team") or {}).get("id") for c in comp.get("competitors", []))
                start = parse_espn_date(ev["date"]).astimezone(CENTRAL)
                sunday_night = (day.weekday() == 6 and comp.get("timeValid", True) is not False
                                and start.hour >= 18)
                address = (comp.get("venue") or {}).get("address") or {}
                abroad = address.get("country") not in (None, "", "USA")
                wanted = ((NFL_NON_SUNDAY_GAMES and day.weekday() != 6) or ids in rivalries
                          or (seeds and ids <= set(seeds)) or (NFL_SUNDAY_NIGHT and sunday_night)
                          or (NFL_INTERNATIONAL and abroad))
                if day.weekday() == 6:
                    sundays.add(day)
                if wanted:
                    city = {"Saint-Denis": "Paris"}.get(address.get("city"), address.get("city"))
                    title = nfl_title(ev, week) + (f" ({city})" if abroad and city else "")
                    events.append(espn_event(ev, "football/nfl", title, 3.5, "NFL"))
            if NFL_WEEK_BANNERS and sundays:
                sunday = min(sundays)
                events.append(Event(uid=f"nfl-week-{season}-{week}", title=f"NFL Week {week}",
                                    start=sunday, categories=["NFL"]))
    if NFL_PLAYOFFS:
        for week in range(1, 6):
            data = fetch_json(f"{ESPN}/football/nfl/scoreboard?seasontype=3&week={week}&dates={season}")
            for ev in data.get("events", []):
                note = _note(ev["competitions"][0]) or "NFL Playoffs"
                if "Pro Bowl" in note:
                    continue
                matchup = espn_matchup_title(ev)
                title = note if _teams_unknown(matchup) else f"{note}: {matchup}"
                events.append(espn_event(ev, "football/nfl", title, 3.5, "NFL Playoffs"))
    return events


def _involves_tcu(ev):
    return any((c.get("team") or {}).get("id") in TCU_ESPN_IDS
               for c in ev["competitions"][0].get("competitors", []))


_CFB_RANKS = None
CFB_RANK_SOURCE = "not loaded"
CFB_RANK_SAVE = None


def cfb_ranks():
    """{team id: rank} for college football. The AP poll is locked in each Sunday at
    2:00 PM CT (saved as cfb_ranks.json so the rest of the week reuses it). Once the
    CFP committee rankings come out each Tuesday, they're used until the next Sunday
    2:00 PM, when the new AP poll takes over. The final CFP rankings (Selection
    Day, a Sunday in December) are locked for the rest of the season: bowls,
    the playoff and the title game."""
    global _CFB_RANKS, CFB_RANK_SOURCE, CFB_RANK_SAVE
    if _CFB_RANKS is not None:
        return _CFB_RANKS
    now = datetime.now(CENTRAL)
    sunday = (now - timedelta(days=(now.weekday() - 6) % 7)).replace(hour=14, minute=0, second=0, microsecond=0)
    if sunday > now:
        sunday -= timedelta(days=7)   # before 2 PM Sunday: still last week's poll
    season = nfl_season()
    polls = fetch_json(f"{ESPN}/football/college-football/rankings").get("rankings", [])

    def top25(poll):
        return {r["team"]["id"]: r["current"] for r in poll.get("ranks", []) if r.get("current", 99) <= 25}

    def this_season(poll):
        return poll and (poll.get("season") or {}).get("year") == season

    try:
        saved = fetch_json(f"{SITE_URL}/cfb_ranks.json", retries=1)
    except (RuntimeError, ValueError):
        saved = {}
    cfp = next((p for p in polls if p.get("type") == "cfp"), None)

    # Final CFP rankings: released on Selection Day, a Sunday (the weekly ones
    # come out Tuesdays). Once out, they stay for the rest of the season.
    if this_season(cfp) and parse_espn_date(cfp["date"]).astimezone(CENTRAL).weekday() == 6:
        _CFB_RANKS = top25(cfp)
        CFB_RANK_SOURCE = f"final CFP rankings ({cfp['date'][:10]}, locked for bowls and the playoff)"
        CFB_RANK_SAVE = {"final_cfp": season, "date": cfp["date"][:10], "ranks": _CFB_RANKS}
        return _CFB_RANKS
    if saved.get("final_cfp") == season and saved.get("ranks"):
        _CFB_RANKS = saved["ranks"]
        CFB_RANK_SOURCE = f"final CFP rankings ({saved.get('date')}, locked for bowls and the playoff)"
        CFB_RANK_SAVE = saved
        return _CFB_RANKS

    if this_season(cfp) and parse_espn_date(cfp["date"]) >= sunday:
        _CFB_RANKS, CFB_RANK_SOURCE = top25(cfp), f"CFP rankings ({cfp['date'][:10]})"
        CFB_RANK_SAVE = saved or None   # keep this week's locked AP poll on file
        return _CFB_RANKS

    week_of = sunday.strftime("%Y-%m-%d %H:%M")
    if saved.get("week_of") == week_of and saved.get("ranks"):
        _CFB_RANKS, CFB_RANK_SOURCE = saved["ranks"], f"AP poll locked {week_of} CT"
        CFB_RANK_SAVE = saved
        return _CFB_RANKS
    ap = next((p for p in polls if p.get("type") == "ap"), None)
    if this_season(ap) and parse_espn_date(ap["date"]).date() >= sunday.date():
        _CFB_RANKS, CFB_RANK_SOURCE = top25(ap), f"AP poll locked {week_of} CT"
        CFB_RANK_SAVE = {"week_of": week_of, "ranks": _CFB_RANKS}
    else:
        # This week's poll isn't out yet: keep last week's until it is.
        _CFB_RANKS = saved.get("ranks") or (top25(ap) if this_season(ap) else {})
        CFB_RANK_SOURCE = "AP poll (waiting for this week's)"
        CFB_RANK_SAVE = saved or None
    return _CFB_RANKS


def top25_matchups(league, season, label, hours, rivalries=(), vs_ranked=(), ranked_non_saturday=False,
                   ranked_team_vs_p4=()):
    """Every remaining regular-season game between two teams in the current Top 25,
    every game between the rivalry pairs (ranked or not), and every game where a
    "vs_ranked" team plays a current Top 25 team. Reads each team's schedule, so it
    covers the rest of the season. College football uses cfb_ranks() (AP locked on
    Sundays, CFP rankings once they're out); basketball uses the latest AP poll."""
    if league == "football/college-football":
        ranks = cfb_ranks()
    else:
        polls = fetch_json(f"{ESPN}/{league}/rankings").get("rankings", [])
        ap = next((p for p in polls if p.get("name") == "AP Top 25"), None)
        ranks = {}
        if ap and (ap.get("season") or {}).get("year") == season:  # this season's poll is out
            ranks = {r["team"]["id"]: r["current"] for r in ap.get("ranks", []) if r.get("current", 99) <= 25}
    rivalries = {frozenset((str(a), str(b))) for a, b in rivalries}
    teams = set(ranks) | {t for pair in rivalries for t in pair}
    events, seen = [], set()
    for team_id in sorted(teams):
        data = fetch_json(f"{ESPN}/{league}/teams/{team_id}/schedule?season={season}&seasontype=2")
        for ev in data.get("events", []):
            comp = ev["competitions"][0]
            ids = [(c.get("team") or {}).get("id") for c in comp.get("competitors", [])]
            vs_ranked = {str(t) for t in vs_ranked}
            # A ranked team playing a DIFFERENT team from the vs_ranked list
            ranked_vs_big = any(a in ranks and b in vs_ranked for a in ids for b in ids if a != b)
            # Any ranked team playing on a day other than Saturday
            ranked_weeknight = (ranked_non_saturday and any(i in ranks for i in ids)
                                and game_day(ev).weekday() != 5)
            # A ranked team from `ranked_team_vs_p4` (Texas schools) vs a Power Four opponent
            texas_vs_p4 = bool(ranked_team_vs_p4) and any(
                a in ranks and a in ranked_team_vs_p4 and b in p4_team_ids()
                for a in ids for b in ids if a != b)
            wanted = (all(i in ranks for i in ids) or frozenset(ids) in rivalries or ranked_vs_big
                      or ranked_weeknight or texas_vs_p4)
            if ev["id"] in seen or not wanted or _involves_tcu(ev):
                continue
            if game_day(ev) < TODAY:
                continue
            seen.add(ev["id"])
            for c in comp["competitors"]:  # show this week's poll ranks
                c["curatedRank"] = {"current": ranks.get(c["team"]["id"], 99)}
            events.append(espn_event(ev, league, hours=hours, category=label,
                                     rank=True, use_location=True))
    return events


_P4_IDS = None


def p4_team_ids():
    """Every Power Four team's ESPN id (from the conference standings) plus Notre Dame."""
    global _P4_IDS
    if _P4_IDS is None:
        _P4_IDS = set(P4_EXTRA_TEAMS)
        for group in P4_CONFERENCES:
            data = fetch_json("https://site.api.espn.com/apis/v2/sports/football/college-football/"
                              f"standings?group={group}&season={nfl_season()}")
            for part in [data] + data.get("children", []):
                for row in (part.get("standings") or {}).get("entries", []):
                    _P4_IDS.add(row["team"]["id"])
    return _P4_IDS


def _bowl_eligible(comp):
    """Both teams Power Four, Texas Group of Five, currently ranked, or a bowl extra."""
    extra = {str(t) for t in BOWL_EXTRA_TEAMS + TEXAS_G6} | set(cfb_ranks()) | p4_team_ids()
    teams = [(c.get("team") or {}) for c in comp.get("competitors", [])]
    return len(teams) == 2 and all(t.get("id") in extra or t.get("conferenceId") in P4_CONFERENCES
                                   for t in teams)


def _both_p4(comp):
    teams = [c.get("team") or {} for c in comp.get("competitors", [])]
    return len(teams) == 2 and all(
        t.get("conferenceId") in P4_CONFERENCES or t.get("id") in P4_EXTRA_TEAMS for t in teams)


def p4_non_saturday(league):
    """Remaining regular-season Power Four vs Power Four games not played on a Saturday,
    plus a "College Football Week N" banner on each Saturday."""
    events = []
    current = fetch_json(f"{ESPN}/{league}/scoreboard?groups=80&limit=300")
    calendar = (current.get("leagues") or [{}])[0].get("calendar", [])
    regular = next((c for c in calendar if c.get("label") == "Regular Season"), {})
    weeks = [int(w["value"]) for w in regular.get("entries", [])]
    this_week = (current.get("week") or {}).get("number", 1)
    if (current.get("season") or {}).get("type") != 2:
        return events  # regular season is over
    ranks = cfb_ranks()
    if CFB_WEEK_BANNERS:
        # Through the Saturday after Thanksgiving (4th Thursday of November).
        nov1 = date(nfl_season(), 11, 1)
        last_saturday = nov1 + timedelta(days=(3 - nov1.weekday()) % 7 + 21 + 2)
        for entry in regular.get("entries", []):
            saturday = central_date(parse_espn_date(entry["startDate"])) + timedelta(days=5)
            if saturday > last_saturday:
                continue
            # Title starts with text (emoji at the end, no category emoji) so the
            # iPhone lists it above the day's all-day "time TBA" games.
            events.append(Event(uid=f"cfb-week-{nfl_season()}-{entry['value']}",
                                title=f"College Football {entry['label']} \U0001F393\U0001F3C8",
                                start=saturday, categories=["CFB Week"]))
    for week in [w for w in weeks if w >= this_week]:
        data = fetch_json(f"{ESPN}/{league}/scoreboard?seasontype=2&week={week}"
                          f"&dates={nfl_season()}&groups=80&limit=300")
        for ev in data.get("events", []):
            comp = ev["competitions"][0]
            day = game_day(ev)
            if day.weekday() == 5 or day < TODAY or not _both_p4(comp) or _involves_tcu(ev):
                continue
            for c in comp["competitors"]:  # this week's AP ranks
                c["curatedRank"] = {"current": ranks.get(c["team"]["id"], 99)}
            events.append(espn_event(ev, league, hours=3.5, category="Top 25",
                                     rank=True, use_location=True))
    return events


def college_football():
    events = []
    league = "football/college-football"
    if CFB_TITLE_GAMES:
        # Conference title games are in the last regular-season weeks.
        calendar = (fetch_json(f"{ESPN}/{league}/scoreboard").get("leagues") or [{}])[0].get("calendar", [])
        regular = next((c for c in calendar if c.get("label") == "Regular Season"), {})
        last_weeks = [int(w["value"]) for w in regular.get("entries", [])][-2:]
        for week in last_weeks:
            data = fetch_json(f"{ESPN}/{league}/scoreboard?seasontype=2&week={week}"
                              f"&dates={nfl_season()}&groups=80&limit=300")
            for ev in data.get("events", []):
                note = _note(ev["competitions"][0])
                if note.endswith(" Championship") and not _involves_tcu(ev):
                    for c in ev["competitions"][0].get("competitors", []):   # this week's ranks
                        c["curatedRank"] = {"current": cfb_ranks().get((c.get("team") or {}).get("id"), 99)}
                    matchup = _matchup(ev["competitions"][0], rank=True, use_location=True)[0]
                    title = note if "TBD" in matchup else f"{note}: {matchup}"
                    events.append(espn_event(ev, league, title, 3.5, "Conference Title"))
    if CFB_TOP25_MATCHUPS:
        # Big programs and Texas Power Four teams also count against any current Top 25
        # team, even when they're unranked themselves.
        # Also any ranked team playing on a day other than Saturday.
        # And any ranked Texas school vs a Power Four opponent.
        texas_schools = {str(t) for t in TEXAS_P4 + TEXAS_G6 + [2628]} if RANKED_TEXAS_VS_P4 else set()
        events += top25_matchups(league, nfl_season(), "Top 25", 3.5, CFB_RIVALRIES,
                                 CFB_BIG_PROGRAMS + TEXAS_P4, ranked_non_saturday=True,
                                 ranked_team_vs_p4=texas_schools)
    if P4_NON_SATURDAY:
        events += p4_non_saturday(league)
    if COLLEGE_FOOTBALL_PLAYOFF or P4_BOWLS:
        data = fetch_json(f"{ESPN}/{league}/scoreboard?seasontype=3&week=1&dates={nfl_season()}&limit=100")
        for ev in data.get("events", []):
            comp = ev["competitions"][0]
            note = _note(comp)
            if "College Football Playoff" not in note:
                # Other bowls: only when both teams are set and both qualify
                if P4_BOWLS and "Bowl" in note and _bowl_eligible(comp) and not _involves_tcu(ev):
                    bowl = re.sub(r"\s+Presented by.*$", "", note, flags=re.I)
                    for c in comp.get("competitors", []):   # this week's AP/CFP ranks
                        c["curatedRank"] = {"current": cfb_ranks().get((c.get("team") or {}).get("id"), 99)}
                    matchup = _matchup(comp, rank=True, use_location=True)[0].replace(" @ ", " vs ")
                    events.append(espn_event(ev, league, f"{bowl}: {matchup}", 3.5, "Bowl"))
                continue
            if not COLLEGE_FOOTBALL_PLAYOFF:
                continue
            note = (note.replace("College Football Playoff", "CFP")
                        .replace(" at the ", " – "))
            note = re.sub(r"\s+Presented by.*$", "", note, flags=re.I)
            # In CFP games ESPN's number for each team is its playoff seed (1-12)
            matchup = _matchup(ev["competitions"][0], rank=True, use_location=True)[0].replace(" @ ", " vs ")
            title = note if "TBD" in matchup else f"{note}: {matchup}"
            events.append(espn_event(ev, league, title, 3.5, "CFP"))
    return events


def _scoreboard_days(league, first, last, extra=""):
    """Day-by-day scoreboards (ESPN has no date-range query for these leagues),
    only while today is within a month of the window."""
    if not (first - timedelta(days=30) <= TODAY <= last):
        return
    day = max(first, TODAY - timedelta(days=KEEP_PAST_DAYS))
    while day <= last:
        yield from fetch_json(f"{ESPN}/{league}/scoreboard?dates={day:%Y%m%d}{extra}").get("events", [])
        day += timedelta(days=1)


def mlb_postseason():
    events = []
    if not MLB_PLAYOFFS:
        return events
    year = TODAY.year
    for ev in _scoreboard_days("baseball/mlb", date(year, 9, 25), date(year, 11, 10)):
        if (ev.get("season") or {}).get("type") != 3:  # postseason only
            continue
        note = _note(ev["competitions"][0]) or "MLB Playoffs"
        # "World Series - Game 6 If Necessary" -> "World Series Game 6 (if necessary)"
        label = note.replace(" - ", " ").replace(" If Necessary", " (if necessary)")
        for short, full in MLB_ROUND_NAMES.items():
            label = label.replace(short, full)
        matchup = espn_matchup_title(ev)
        title = label if _teams_unknown(matchup) else f"{label}: {matchup}"
        events.append(espn_event(ev, "baseball/mlb", title, 3.0, "MLB Playoffs"))
    return events


def usmnt():
    """U.S. national team games in the tournaments above, e.g.
    "Gold Cup Final: USA vs Mexico", "Women's World Cup Group Stage: USA vs Vietnam"."""
    events = []
    year = TODAY.year
    for name, (league, first, last, rounds, us_id) in USMNT_TOURNAMENTS.items():
        for ev in _scoreboard_days(f"soccer/{league}", date(year, *first), date(year, *last)):
            comp = ev["competitions"][0]
            teams = {(c.get("team") or {}).get("id"): c for c in comp.get("competitors", [])}
            if us_id not in teams:
                continue
            stage = (ev.get("season") or {}).get("slug", "")
            if rounds and stage not in rounds:
                continue
            opponent = next(((c.get("team") or {}).get("displayName") or "TBD"
                             for i, c in teams.items() if i != us_id), "TBD")
            # "semifinals" -> "Semifinal", "3rd-place-match" -> "3rd Place Match"
            round_name = (stage.replace("-", " ").title().replace("3Rd", "3rd")
                          .replace("finals", "final").replace(" Of ", " of "))
            title = f"{name} {round_name}: USA vs {opponent}".replace(f"{name} :", f"{name}:")
            events.append(espn_event(ev, f"soccer/{league}", title, 2.0, "USMNT"))
    return events


SOCCER = f"{ESPN}/soccer"


def _soccer_title(comp, ranks=None, prefix=""):
    """ "#2 Arsenal vs #5 Chelsea" (home team first, table spot for top-N teams)."""
    teams = {c.get("homeAway"): c for c in comp.get("competitors", [])}

    def name(c):
        team = c.get("team") or {}
        n = team.get("shortDisplayName") or team.get("displayName") or "TBD"
        n = SOCCER_NAMES.get(n, n)
        r = (ranks or {}).get(team.get("id"))
        return f"#{r} {n}" if r else n

    matchup = f"{name(teams.get('home', {}))} vs {name(teams.get('away', {}))}"
    return f"{prefix}: {matchup}" if prefix else matchup


def _soccer_round(slug):
    return {"knockout-round-playoffs": "Knockout Playoff", "round-of-16": "Round of 16",
            "quarterfinals": "Quarterfinal",
            "semifinals": "Semifinal", "final": "Final"}.get(slug, slug.replace("-", " ").title())


def matchup_first(event, label):
    """Matchup alone in the title (so it's readable on the calendar) and the event
    name, e.g. "Players Era 8 Semifinal", as the first line of the notes."""
    event.description = f"{label}\n{event.description}" if event.description else label
    return event


def european_soccer():
    events, seen = [], set()

    # Exact US channels from the next two weeks of scoreboards (team fixture lists don't have them).
    tv = {}
    for league in list(SOCCER_LEAGUES) + ["uefa.champions"]:
        for offset in range(15):
            day = TODAY + timedelta(days=offset)
            if day.weekday() < 5 and league != "uefa.champions":
                continue
            for ev in fetch_json(f"{SOCCER}/{league}/scoreboard?dates={day:%Y%m%d}").get("events", []):
                label = espn_tv(ev["competitions"][0])
                if "TBA" not in label:
                    tv[ev["id"]] = label

    def add(ev, league, title, category, why=""):
        if ev["id"] not in seen:
            seen.add(ev["id"])
            label, _, matchup = title.partition(": ")
            if label.startswith("Champions League") and matchup:
                e = matchup_first(espn_event(ev, f"soccer/{league}", matchup, 2.0, category), label)
            else:
                e = espn_event(ev, f"soccer/{league}", title, 2.0, category)
            e.rule = why  # which rule picked the game (for checking the list; not shown)
            default = SOCCER_LEAGUES.get(league, {}).get("tv") or (UCL_TV if league == "uefa.champions" else "")
            if "TBA" in e.location:
                e.location = tv.get(ev["id"]) or (tv_label([default]) if default else e.location)
            events.append(e)

    # Current table spots: {league: {team id: rank}} for teams high enough to show.
    ranks = {}
    for league, rule in SOCCER_LEAGUES.items():
        data = fetch_json(f"https://site.api.espn.com/apis/v2/sports/soccer/{league}/standings")
        rows = (data.get("children") or [{}])[0].get("standings", {}).get("entries", [])
        ranks[league] = {}
        for row in rows:
            rank = next((s.get("value") for s in row.get("stats", []) if s.get("name") == "rank"), None)
            if rank and int(rank) <= rule["show_rank"]:
                ranks[league][row["team"]["id"]] = int(rank)
    all_ranks = {t: r for league_ranks in ranks.values() for t, r in league_ranks.items()}

    def top_teams(league):
        n = SOCCER_LEAGUES[league]["top_matchup"]
        return {t for t, r in ranks[league].items() if n and r <= n}

    teams = set(UCL_BIG_CLUBS)
    for league in SOCCER_LEAGUES:
        teams |= top_teams(league)

    def label(ev, home_league):
        """Competition name in front of the matchup, except for the clubs' own league."""
        league = (ev.get("league") or {}).get("slug", "")
        if league == home_league:
            return ""
        name = (ev.get("league") or {}).get("shortName", "")
        return name.replace("UEFA ", "")

    # Each team's upcoming fixtures in every competition.
    domestic = {g[2]: next(l for l, r in SOCCER_LEAGUES.items() if r["category"] == g[2]) for g in SOCCER_GROUPS}
    for team_id in sorted(teams):
        for ev in fetch_json(f"{SOCCER}/all/teams/{team_id}/schedule?fixture=true").get("events", []):
            league = (ev.get("league") or {}).get("slug", "")
            comp = ev["competitions"][0]
            ids = frozenset((c.get("team") or {}).get("id") for c in comp.get("competitors", []))
            weekend = game_day(ev).weekday() >= 5
            if "friendly" in league or len(ids) != 2:
                continue
            group = next((g for g in SOCCER_GROUPS if ids <= set(g[1]) and g[3] in (None, league)), None)
            if group:
                prefix = label(ev, domestic[group[2]])
                add(ev, league, _soccer_title(comp, all_ranks, prefix), group[2], group[0])
            elif league in SOCCER_LEAGUES and ids <= top_teams(league):
                rule = SOCCER_LEAGUES[league]
                add(ev, league, _soccer_title(comp, ranks[league]), rule["category"],
                    f"Top {rule['top_matchup']} matchup")
            elif league == "uefa.champions" and ids <= UCL_BIG_CLUBS:
                add(ev, league, _soccer_title(comp, prefix="Champions League"), "Champions League",
                    "Champions League big clubs")
            elif weekend and league == "uefa.champions":
                add(ev, league, _soccer_title(comp, prefix="Champions League"), "Champions League",
                    "Champions League weekend")

    # Champions League knockouts: the playoff round when a big club is involved, then
    # every game from the round of 16 on.
    year = TODAY.year
    for ev in _scoreboard_days("soccer/uefa.champions", date(year, 2, 1), date(year, 6, 7)):
        stage = (ev.get("season") or {}).get("slug", "")
        comp = ev["competitions"][0]
        ids = {(c.get("team") or {}).get("id") for c in comp.get("competitors", [])}
        playoff = stage == "knockout-round-playoffs" and ids & UCL_BIG_CLUBS
        if stage in UCL_KNOCKOUT_ROUNDS or playoff:
            # "2nd Leg - Arsenal advance 3-1 on aggregate" -> "2nd Leg" (no spoilers)
            leg = _note(comp).split(" - ")[0] if "Leg" in _note(comp) else ""
            label = f"Champions League {_soccer_round(stage)}" + (f" {leg}" if leg else "")
            add(ev, "uefa.champions", _soccer_title(comp, prefix=label), "Champions League",
                "Champions League playoff (big club)" if playoff else "Champions League knockout")

    # Domestic cup finals on a weekend.
    first, last = date(year, 4, 1), date(year, 6, 7)
    if first - timedelta(days=30) <= TODAY <= last:
        day = max(first, TODAY - timedelta(days=KEEP_PAST_DAYS))
        while day <= last:
            if day.weekday() >= 5:
                for league, (name, category) in CUP_FINALS.items():
                    for ev in fetch_json(f"{SOCCER}/{league}/scoreboard?dates={day:%Y%m%d}").get("events", []):
                        if (ev.get("season") or {}).get("slug") == "final":
                            add(ev, league, _soccer_title(ev["competitions"][0], prefix=f"{name} Final"),
                                category, "Cup final")
            day += timedelta(days=1)
    return events


def college_baseball_postseason():
    """Every Super Regional and Men's College World Series game."""
    events = []
    if not COLLEGE_BASEBALL_POSTSEASON:
        return events
    league = "baseball/college-baseball"
    year = TODAY.year
    for ev in _scoreboard_days(league, date(year, 6, 1), date(year, 6, 30), "&limit=200"):
        if _involves_tcu(ev):
            continue  # TCU's own feed has these
        note = _note(ev["competitions"][0])
        # "NCAA Baseball Championship - Austin Super Regional - Game 1"
        # (but not "... - Atlanta Regional - Oklahoma advances to Super Regional")
        parts = note.split(" - ")[1:]
        if parts and parts[0].endswith("Super Regional"):
            label = " ".join(parts)
        elif "College World Series" in note:
            # "Men's College World Series Championship Final - Game 1" -> "CWS Championship Final Game 1"
            label = note.replace("Men's College World Series", "CWS").replace(" - ", " ")
        else:
            continue
        # rank=True shows national seeds (#1-16), e.g. "USC @ #5 North Carolina"
        matchup = _matchup(ev["competitions"][0], rank=True, use_location=True)[0]
        title = label if "TBD" in matchup else f"{label}: {matchup}"
        events.append(espn_event(ev, league, title, 3.0, "College Baseball"))
    return events


_NBA_INJURIES = None


_NBA_NEXT_GAME = {}


def nba_next_game_day(team):
    """The day of a team's next regular-season game that hasn't finished yet."""
    team = str(team)
    if team not in _NBA_NEXT_GAME:
        days = []
        try:
            data = fetch_json(f"{ESPN}/basketball/nba/teams/{team}/schedule?season={nba_season()}&seasontype=2")
            for ev in data.get("events", []):
                done = ((ev["competitions"][0].get("status") or {}).get("type") or {}).get("completed")
                if not done and game_day(ev) >= TODAY:
                    days.append(game_day(ev))
        except RuntimeError:
            pass
        _NBA_NEXT_GAME[team] = min(days) if days else None
    return _NBA_NEXT_GAME[team]


def nba_availability(athlete, day, team=None):
    """'out', 'questionable' or 'ok' for a player in a game on `day`, from ESPN's
    injury report. Out counts if his expected return is after the game (or, with no
    return date, the game is within two weeks). Doubtful (counts as Out) and
    Questionable/Day-To-Day are game-to-game calls, so they apply only to his
    team's next game (`team` given), or games within 3 days if the team isn't known."""
    global _NBA_INJURIES
    if _NBA_INJURIES is None:
        _NBA_INJURIES = {}
        try:
            for team in fetch_json(f"{ESPN}/basketball/nba/injuries").get("injuries", []):
                for item in team.get("injuries", []):
                    link = next((l.get("href", "") for l in (item.get("athlete") or {}).get("links", [])), "")
                    found = re.search(r"/id/(\d+)", link)
                    if found:
                        back = ((item.get("details") or {}).get("returnDate") or "")[:10]
                        _NBA_INJURIES[found.group(1)] = ((item.get("status") or "").lower(), back)
        except RuntimeError:
            pass   # no injury report this run: treat everyone as available
    status, back = _NBA_INJURIES.get(str(athlete), ("", ""))
    days_away = (day - TODAY).days
    if status == "out" and ((back and back > str(day)) or (not back and days_away <= 14)):
        return "out"
    next_game = (day == nba_next_game_day(team)) if team else days_away <= 3
    if status == "doubtful" and next_game:
        return "out"   # doubtful: assume he sits
    if status in ("day-to-day", "questionable") and next_game:
        return "questionable"
    return "ok"


def nba_played(event_id, athlete):
    """Whether the player got into the game, from ESPN's box score."""
    try:
        box = fetch_json(f"{ESPN}/basketball/nba/summary?event={event_id}").get("boxscore", {})
    except RuntimeError:
        return True   # can't tell: assume he played rather than move the return
    for team in box.get("players", []):
        for group in team.get("statistics", []):
            for row in group.get("athletes", []):
                if str((row.get("athlete") or {}).get("id")) == str(athlete):
                    minutes = (row.get("stats") or ["0"])[0]
                    return not row.get("didNotPlay") and minutes not in ("0", "--", "")
    return False


def nba_seeds(season):
    """{team id: "#1W"} for the current top seeds in each conference."""
    data = fetch_json(f"https://site.api.espn.com/apis/v2/sports/basketball/nba/standings?season={season}")
    seeds = {}
    for conf in data.get("children", []):
        letter = "E" if "East" in conf.get("name", "") else "W"
        for row in (conf.get("standings") or {}).get("entries", []):
            seed = next((s.get("value") for s in row.get("stats", []) if s.get("name") == "playoffSeed"), None)
            if seed and int(seed) <= NBA_TOP_SEEDS:
                seeds[row["team"]["id"]] = f"#{int(seed)}{letter}"
    return seeds


_NBA_SEEDS = None


def nba_season():
    return TODAY.year + 1 if TODAY.month >= 7 else TODAY.year   # 2026-27 season = 2027


def nba_seed_limit(day, tiers=None):
    """How many top seeds count on `day` under `tiers` (default: the matchup tiers)."""
    season = nba_season()
    tiers = [(date(season - 1 if m >= 7 else season, m, d), n) for (m, d), n in (tiers or NBA_SEED_TIERS)]
    return max((n for start, n in tiers if day >= start), default=0)


def nba_current_seeds():
    """{team id: "#1W"} for the current top seeds, once the first seed tier has started."""
    global _NBA_SEEDS
    if _NBA_SEEDS is None:
        _NBA_SEEDS = nba_seeds(nba_season()) if nba_seed_limit(TODAY, NBA_SEED_DISPLAY_TIERS) else {}
    return _NBA_SEEDS


def nba_seed(team_id, day, tiers=None):
    """A team's seed number if it counts for a game on `day` under `tiers`, else None."""
    label = nba_current_seeds().get(team_id)
    number = int(re.match(r"#(\d+)", label).group(1)) if label else None
    return number if number and number <= nba_seed_limit(day, tiers) else None


def nba_seeded_matchup(ev):
    """"#3E Knicks @ #1W Thunder": seeds shown only within that game date's tier."""
    comp = ev["competitions"][0]
    side = {c.get("homeAway"): c for c in comp["competitors"]}
    if len(side) < 2:
        return espn_matchup_title(ev)
    day = game_day(ev)
    seeds = nba_current_seeds()

    def name(c):
        tid = (c.get("team") or {}).get("id")
        return f"{seeds[tid]} {_team_name(c)}" if nba_seed(tid, day, NBA_SEED_DISPLAY_TIERS) else _team_name(c)

    sep = "vs" if comp.get("neutralSite") else "@"
    return f"{name(side['away'])} {sep} {name(side['home'])}"


_NBA_ROSTERS = {}
NBA_INJURY_WARNINGS = []


def _player_key(name):
    """"Nikola Jokić" / "Jaren Jackson Jr." -> "nikola jokic" / "jaren jackson"."""
    import unicodedata
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    plain = re.sub(r"[^a-z ]", "", plain.replace("-", " "))
    return re.sub(r" (jr|sr|ii|iii|iv)$", "", re.sub(r"\s+", " ", plain).strip())


def nba_listed_ids(team_id, names):
    """ESPN athlete ids for the listed players who are on this team's roster now.
    A name that isn't on the roster is skipped and noted for a calendar warning."""
    if team_id not in _NBA_ROSTERS:
        roster = fetch_json(f"{ESPN}/basketball/nba/teams/{team_id}/roster").get("athletes", [])
        _NBA_ROSTERS[team_id] = {_player_key(a.get("fullName", "")): a["id"] for a in roster}
    ids = []
    for name in names:
        found = _NBA_ROSTERS[team_id].get(_player_key(name))
        if found:
            ids.append(found)
        elif (name, team_id) not in NBA_INJURY_WARNINGS:
            NBA_INJURY_WARNINGS.append((name, team_id))
    return ids


def nba_rule_players():
    """{team id: every player named in that team's injury rules}."""
    players = {}
    for team, names in NBA_TIER1.items():
        players.setdefault(team, []).extend(names)
    for team, (_, names) in NBA_TIER2.items():
        players.setdefault(team, []).extend(names)
    for team, groups in NBA_ALSO_OFF.items():
        for group in groups:
            players.setdefault(team, []).extend(group)
    for team, (star, core, bench, *_) in NBA_STAR_DEPTH.items():
        players.setdefault(team, []).extend([star] + core + bench)
    return players


def nba_injury_reason(event):
    """Why a regular-season game should come off (a listed star out, or a team's
    Tier 2 threshold met), or None to keep it. Out = Out or Doubtful."""
    for tid in getattr(event, "team_ids", []):
        team = int(tid) if tid and tid.isdigit() else None
        out = lambda names: [a for a in nba_listed_ids(team, names) if nba_availability(a, event.day, team) == "out"]
        if team in NBA_STAR_DEPTH:   # replaces this team's Tier 1 / Tier 2
            star, core, bench, bench_needed, bench_needed_no_core = NBA_STAR_DEPTH[team]
            star_ids = nba_listed_ids(team, [star])
            bench_ids = nba_listed_ids(team, bench)
            bench_playing = len(bench_ids) - len(out(bench))
            if out([star]) and star_ids:
                if out(core) or bench_playing < bench_needed:
                    return (f"{star} out, and " + (f"{', '.join(_athlete_name(team, a) for a in out(core))} out"
                            if out(core) else f"only {bench_playing} of {len(bench)} bench playing"))
            elif len(out(core)) == len(core) and bench_playing < bench_needed_no_core:
                return (f"{' and '.join(core)} out, and " if core else "") + f"only {bench_playing} of {len(bench)} bench playing"
            continue
        for group in NBA_ALSO_OFF.get(team, []):
            if len(nba_listed_ids(team, group)) == len(group) and len(out(group)) == len(group):
                return f"Override: {' and '.join(group)} out"
        for athlete in nba_listed_ids(team, NBA_TIER1.get(team, [])) if team in NBA_TIER1 else []:
            if nba_availability(athlete, event.day, team) == "out":
                return f"Tier 1: {_athlete_name(team, athlete)} out"
        if team in NBA_TIER2:
            need, names = NBA_TIER2[team]
            out = [a for a in nba_listed_ids(team, names) if nba_availability(a, event.day, team) == "out"]
            if len(out) >= need:
                return f"Tier 2: {', '.join(_athlete_name(team, a) for a in out)} out"
    return None


def _athlete_name(team, athlete):
    names = NBA_TIER1.get(team, []) + NBA_TIER2.get(team, (0, []))[1]
    if team in NBA_STAR_DEPTH:
        star, core, bench, *_ = NBA_STAR_DEPTH[team]
        names += [star] + core + bench
    return next((n for n in names if _NBA_ROSTERS[team].get(_player_key(n)) == athlete), athlete)


NBA_INJURY_REMOVED = []


def nba_regular_season():
    league = "basketball/nba"
    season = nba_season()
    seeds = nba_current_seeds()
    seeded_matchup = nba_seeded_matchup
    # Seed matchups fill the 4 weeks after the later of today and the rule's start
    # (Nov 17), so before Nov 17 the window reaches 4 weeks past Nov 17.
    first_tier = min(date(season - 1 if m >= 7 else season, m, d) for (m, d), _ in NBA_SEED_TIERS)
    window_end = max(TODAY, first_tier) + timedelta(days=NBA_SEED_WINDOW_DAYS)
    rivalries = {frozenset((str(a), str(b))) for a, b in NBA_RIVALRIES}
    venues = {team: (arena, place) for team, arena, place in NBA_VENUE_GAMES}
    early_group = {str(t) for t in NBA_EARLY_GROUP}
    early_until = date(season - 1, *NBA_EARLY_GROUP_UNTIL)
    teams = {t for pair in rivalries for t in pair} | set(seeds) | set(venues)
    if TODAY <= early_until:
        teams |= early_group

    events, seen = [], set()
    for team_id in sorted(teams):
        data = fetch_json(f"{ESPN}/{league}/teams/{team_id}/schedule?season={season}&seasontype=2")
        for ev in data.get("events", []):
            comp = ev["competitions"][0]
            ids = [(c.get("team") or {}).get("id") for c in comp.get("competitors", [])]
            in_window = game_day(ev) <= window_end
            top_matchup = in_window and all(nba_seed(i, game_day(ev)) for i in ids)
            arena, place = venues.get(team_id, (None, ""))
            at_venue = arena and arena in ((comp.get("venue") or {}).get("fullName") or "")
            early = set(ids) <= early_group and len(set(ids)) == 2 and game_day(ev) <= early_until
            if ev["id"] in seen or not (frozenset(ids) in rivalries or top_matchup or at_venue or early):
                continue
            seen.add(ev["id"])
            title = nba_seeded_matchup(ev)
            if at_venue:
                title += f" ({place})"
            events.append(espn_event(ev, league, title, 2.5, "NBA", local_tv=NBA_LOCAL_TV))

    def visits(team, host, seasons=None):
        found = []
        for year in seasons or (season,):
            try:
                found += fetch_json(f"{ESPN}/{league}/teams/{team}/schedule?season={year}&seasontype=2").get("events", [])
            except RuntimeError:
                pass   # that season's schedule isn't out yet
        for ev in sorted(found, key=lambda ev: ev["date"]):
            home = next((c for c in ev["competitions"][0]["competitors"] if c.get("homeAway") == "home"), {})
            if (home.get("team") or {}).get("id") == str(host):
                yield ev

    def add_visit(ev, title):
        nonlocal events
        events = [e for e in events if not e.uid.endswith(f"-{ev['id']}")]
        events.append(espn_event(ev, league, title, 2.5, "NBA", local_tv=NBA_LOCAL_TV))

    # Return games: the first visit he actually plays in (skipping games he's Out for or
    # sat out), tagged "(questionable)" when he's Day-To-Day.
    for athlete, name, visitor, host, label in NBA_RETURN_GAMES:
        for ev in visits(visitor, host, NBA_RETURN_SEASONS):
            completed = ((ev["competitions"][0].get("status") or {}).get("type") or {}).get("completed")
            if completed:
                if nba_played(ev["id"], athlete):
                    add_visit(ev, f"{seeded_matchup(ev)} ({label})")
                    break
                continue   # he didn't play: the return is still to come
            status = nba_availability(athlete, game_day(ev), visitor)
            if status == "out":
                continue   # listed Out for this one: the next visit is the return
            tag = f" ({name} questionable)" if status == "questionable" else ""
            add_visit(ev, f"{seeded_matchup(ev)} ({label}){tag}")
            break

    # Star visits: every game at the former team's arena while the player is still there.
    for athlete, name, team, host, label in NBA_STAR_VISITS:
        try:
            info = fetch_json(f"https://site.web.api.espn.com/apis/common/v3/sports/basketball/nba/athletes/{athlete}")
            current = str(((info.get("athlete") or {}).get("team") or {}).get("id"))
        except RuntimeError:
            continue  # can't confirm the player's team this run; skip rather than guess
        if current != str(team):
            continue
        for ev in visits(team, host):
            completed = ((ev["competitions"][0].get("status") or {}).get("type") or {}).get("completed")
            status = "ok" if completed else nba_availability(athlete, game_day(ev), team)
            if status == "out":
                continue   # listed Out for this game: leave it off
            tag = f" ({name} questionable)" if status == "questionable" else ""
            add_visit(ev, f"{seeded_matchup(ev)} ({label}){tag}")

    # Opening night: every game on the first day of the regular season (late
    # October). These replace a rivalry version of the same game so the title
    # says it's opening night.
    if NBA_OPENING_NIGHT and TODAY <= date(season - 1, 11, 5):
        day = date(season - 1, 10, 1)
        while day <= date(season - 1, 11, 5):
            board = fetch_json(f"{ESPN}/{league}/scoreboard?dates={day:%Y%m%d}")
            opening = [ev for ev in board.get("events", []) if (ev.get("season") or {}).get("type") == 2]
            if opening:
                for ev in opening:
                    events = [e for e in events if not e.uid.endswith(f"-{ev['id']}")]
                    events.append(espn_event(ev, league, f"{nba_seeded_matchup(ev)} (Opening Night)", 2.5,
                                             "NBA", local_tv=NBA_LOCAL_TV))
                break
            day += timedelta(days=1)

    # Christmas Day: every game, tagged "(Christmas)" (on top of any return-game label).
    if NBA_CHRISTMAS:
        christmas = date(season - 1, 12, 25)
        if TODAY <= christmas + timedelta(days=2):
            board = fetch_json(f"{ESPN}/{league}/scoreboard?dates={christmas:%Y%m%d}")
            for ev in board.get("events", []):
                if (ev.get("season") or {}).get("type") != 2:
                    continue
                # keep a return-game / star-visit label if this game already has one
                old = next((e for e in events if e.uid.endswith(f"-{ev['id']}")), None)
                label = old.title if old and "(" in old.title else seeded_matchup(ev)
                events = [e for e in events if e is not old]
                events.append(espn_event(ev, league, f"{label} (Christmas)", 2.5,
                                         "NBA", local_tv=NBA_LOCAL_TV))

    # NBA Cup semifinals and final (December). These replace a rivalry/top-seed
    # version of the same game so the title says it's the Cup.
    for ev in _scoreboard_days(league, date(TODAY.year, 12, 1), date(TODAY.year, 12, 22)):
        label = NBA_CUP_ROUNDS.get(_note(ev["competitions"][0]))
        if label:
            events = [e for e in events if not e.uid.endswith(f"-{ev['id']}")]
            matchup = espn_matchup_title(ev)
            title = label if _teams_unknown(matchup) else f"{label}: {seeded_matchup(ev)}"
            events.append(espn_event(ev, league, title, 2.5, "NBA", local_tv=NBA_LOCAL_TV))
    # Injury rules beat everything above, quarterfinals included (the NBA Cup semifinals/final,
    # Christmas games and Spurs games in Austin are kept;
    # Rockets games come from the Rockets rule, which these don't touch).
    kept = []
    for e in events:
        cup_final_four = "NBA Cup Semifinal" in e.title or "NBA Cup Final" in e.title
        venue_game = any(f"({place})" in e.title for _, _, place in NBA_VENUE_GAMES)   # Spurs in Austin
        christmas = "(Christmas)" in e.title   # always kept
        reason = None if cup_final_four or venue_game or christmas else nba_injury_reason(e)
        if reason:
            NBA_INJURY_REMOVED.append((e, reason))
        else:
            kept.append(e)
    return kept


def nhl_postseason():
    events = []
    if not NHL_PLAYOFFS:
        return events
    year = TODAY.year
    for ev in _scoreboard_days("hockey/nhl", date(year, 4, 12), date(year, 6, 25)):
        if (ev.get("season") or {}).get("type") != 3:
            continue
        # "East 1st Round - Game 2" -> "East 1st Round Game 2"
        label = _note(ev["competitions"][0]).replace(" - ", " ") or "NHL Playoffs"
        matchup = espn_matchup_title(ev)
        title = label if _teams_unknown(matchup) else f"{label}: {matchup}"
        events.append(espn_event(ev, "hockey/nhl", title, 2.5, "NHL Playoffs"))
    return events


def nba_postseason():
    events = []
    if not NBA_PLAYOFFS:
        return events
    year = TODAY.year
    for ev in _scoreboard_days("basketball/nba", date(year, 4, 10), date(year, 6, 25)):
        if (ev.get("season") or {}).get("type") not in (3, 5):  # playoffs, play-in
            continue
        # "East 1st Round - Game 1" -> "East 1st Round Game 1"
        label = _note(ev["competitions"][0]).replace("NBA Play-In - ", "Play-In ").replace(" - ", " ")
        label = label or "NBA Playoffs"
        matchup = espn_matchup_title(ev)
        title = label if _teams_unknown(matchup) else f"{label}: {matchup}"
        events.append(espn_event(ev, "basketball/nba", title, 2.5, "NBA Playoffs"))
    return events


NCAA_ROUNDS = {"1st Round": "Round of 64", "2nd Round": "Round of 32"}


def march_basketball():
    """Conference tournaments (quarterfinals on) and every NCAA tournament game."""
    events = []
    league = "basketball/mens-college-basketball"
    conf_pattern = re.compile(r"\b(%s) Tournament - (%s)$" % (
        "|".join(map(re.escape, CBB_CONF_TOURNAMENTS)), "|".join(CBB_CONF_ROUNDS)))
    year = TODAY.year
    for ev in _scoreboard_days(league, date(year, 3, 1), date(year, 4, 10), "&groups=50&limit=400"):
        if _involves_tcu(ev):
            continue  # TCU's own feed has these
        comp = ev["competitions"][0]
        note = _note(comp)
        matchup = _matchup(comp, rank=True, use_location=True)[0]
        conf = conf_pattern.search(note)
        if conf:
            label, category = f"{conf.group(1)} Tournament {conf.group(2)}", "Conf Tournament"
        elif MARCH_MADNESS_GAMES and note.startswith("NCAA Men's Basketball Championship"):
            # "NCAA Men's Basketball Championship - South Region - 1st Round"
            parts = note.split(" - ")[1:]
            rnd = NCAA_ROUNDS.get(parts[-1], parts[-1])
            region = f" ({parts[0].replace(' Region', '')})" if len(parts) > 1 else ""
            label, category = f"March Madness {rnd}{region}", "March Madness"
        else:
            continue
        title = label if "TBD" in matchup else f"{label}: {matchup}"
        events.append(espn_event(ev, league, title, 2.0, category))
    return events


def early_season_tournaments():
    """Semifinals and finals of the Maui Invitational and both Players Era events
    (the Eight and the Sixteen), late November. ESPN labels the finals; the
    semifinals are worked out from the bracket: the games the day before the
    final between two teams that haven't lost yet in the tournament."""
    events = []
    league = "basketball/mens-college-basketball"
    games = [ev for ev in _scoreboard_days(league, date(TODAY.year, 11, 15), date(TODAY.year, 12, 5),
                                           "&groups=50&limit=400")
             if any(t in _note(ev["competitions"][0]) for t in EARLY_TOURNAMENTS)]
    # One bracket per ESPN event name: "Southwest Maui Invitational",
    # "Players Era Eight", "Players Era Sixteen"
    brackets = {}
    for ev in games:
        brackets.setdefault(_note(ev["competitions"][0]).split(" - ")[0].strip(), []).append(ev)
    for bracket, mine in brackets.items():
        name = next(t for t in EARLY_TOURNAMENTS if t in bracket)
        display = bracket[bracket.index(name):]   # drop the sponsor ("Southwest ...")
        if display == name:
            display = EARLY_TOURNAMENTS[name]
        mine.sort(key=lambda ev: ev["date"])
        days = sorted({game_day(ev) for ev in mine})
        semi_day = days[-2] if len(days) > 1 else None
        wins, losses = set(), set()
        for ev in mine:
            if semi_day and game_day(ev) < semi_day:
                for c in ev["competitions"][0]["competitors"]:
                    if c.get("winner") is True:
                        wins.add(c["team"]["id"])
                    elif c.get("winner") is False and ev["competitions"][0].get("status", {}).get("type", {}).get("completed"):
                        losses.add(c["team"]["id"])
        unbeaten = wins - losses
        for ev in mine:
            if _involves_tcu(ev):
                continue  # TCU's own feed has these
            comp = ev["competitions"][0]
            note = _note(comp)
            ids = {c["team"]["id"] for c in comp["competitors"]}
            if note.endswith("Championship"):
                label = f"{display} Final"
            elif (game_day(ev) == semi_day and "Place" not in note
                  and len(ids) == 2 and ids <= unbeaten):
                label = f"{display} Semifinal"
            else:
                continue
            matchup = _matchup(comp, rank=True, use_location=True)[0]
            if _teams_unknown(matchup) or "TBD" in matchup:
                events.append(espn_event(ev, league, label, 2.0, "CBB Top 25"))
            else:
                events.append(matchup_first(espn_event(ev, league, matchup, 2.0, "CBB Top 25"), label))
    return events


def college_basketball():
    if not CBB_TOP25_MATCHUPS:
        return []
    season = TODAY.year + 1 if TODAY.month >= 7 else TODAY.year  # 2026-27 season = 2027
    return top25_matchups("basketball/mens-college-basketball", season, "CBB Top 25", 2.0, CBB_RIVALRIES,
                          vs_ranked=CBB_BIG_PROGRAMS)


def golf_banners():
    events = []
    for year in (TODAY.year, TODAY.year + 1):
        data = fetch_json(f"{ESPN}/golf/pga/scoreboard?dates={year}")
        for item in (data.get("leagues") or [{}])[0].get("calendar", []):
            label = item.get("label", "")
            if label not in GOLF_EVENTS:
                continue
            start = central_date(parse_espn_date(item["startDate"]))
            end = central_date(parse_espn_date(item["endDate"]))
            events.append(Event(uid=f"golf-{item.get('id', label + str(start))}",
                                title=GOLF_EVENTS[label][0], start=start, end=end,
                                location=tv_label([GOLF_EVENTS[label][1]]), categories=["Golf"]))
    return events


def tennis():
    """Grand Slams: men's singles matches from the round of 16 on, with seeds, plus a
    banner for the days whose matches aren't posted yet. As each day's matches are
    posted, that day leaves the banner; rest days before the latest posted day drop off,
    so only match days stay on the calendar."""
    events = []
    for name, first, last, tv in TENNIS_SLAMS:
        short = name.replace(" (Tennis)", "")
        matches = []
        # Round-of-16 pairings and times get posted a day or two ahead.
        if first - timedelta(days=3) <= TODAY <= last + timedelta(days=1):
            data = fetch_json(f"{ESPN}/tennis/atp/scoreboard?dates={TODAY:%Y%m%d}")
            for ev in data.get("events", []):
                if not ev.get("major"):
                    continue
                for group in ev.get("groupings", []):
                    if (group.get("grouping") or {}).get("displayName") != TENNIS_DRAW:
                        continue
                    for comp in group.get("competitions", []):
                        rnd = (comp.get("round") or {}).get("displayName", "")
                        if rnd not in TENNIS_ROUNDS:
                            continue

                        def player(c):
                            n = (c.get("athlete") or {}).get("displayName") or "TBD"
                            seed = (c.get("curatedRank") or {}).get("current")
                            return f"#{seed} {n}" if seed and seed < 99 else n

                        players = [player(c) for c in comp.get("competitors", [])] or ["TBD", "TBD"]
                        round_name = "R16" if rnd == "Round 4" else rnd
                        matches.append(Event(uid=f"espn-tennis-{comp['id']}",
                                             title=f"{short} {round_name}: {' vs '.join(players)}",
                                             start=parse_espn_date(comp["date"]), location=tv_label([tv]),
                                             duration_hours=3.0, categories=["Tennis"]))
        events += matches
        # Banner: only the days after the latest day that has posted matches.
        posted = {central_date(m.start) for m in matches}
        banner_first = max([first] + [d + timedelta(days=1) for d in posted])
        if banner_first <= last:
            events.append(Event(uid=f"tennis-{name}-{first.year}".replace(" ", "-"),
                                title=name, start=banner_first, end=last, location=tv_label([tv]),
                                categories=["Tennis"]))
    return events


def horse_races():
    events = []
    eastern = ZoneInfo("America/New_York")
    for race, day, post, place, tv in HORSE_RACES:
        if post:
            start = datetime(day.year, day.month, day.day, *post, tzinfo=eastern)
            title = race
        else:
            start, title = day, f"{race} (post time TBA)"
        events.append(Event(uid=f"horse-{race}-{day.year}".replace(" ", "-"), title=title, start=start,
                            location=tv_label([tv]), description=place, duration_hours=1.0,
                            categories=["Horse Racing"]))
    return events


def _ufc_last_name(athlete):
    """"A. Volkanovski" -> "Volkanovski" (keeps two-word surnames like "Saint Denis")."""
    short = athlete.get("shortName") or athlete.get("displayName") or "TBA"
    return short.split(". ", 1)[1] if ". " in short else short.split()[-1]


def ufc_title_cards():
    if not UFC_TITLE_CARDS:
        return []
    first = (TODAY - timedelta(days=2)).strftime("%Y%m%d")
    last = (TODAY + timedelta(days=UFC_DAYS_AHEAD)).strftime("%Y%m%d")
    board = fetch_json(f"{ESPN}/mma/ufc/scoreboard?dates={first}-{last}&limit=100")
    core = "https://sports.core.api.espn.com/v2/sports/mma/leagues/ufc/events"
    events = []
    for ev in board.get("events", []):
        name = ev.get("name") or ""
        number = re.match(r"UFC (\d+)\b", name)
        if not number:   # Fight Nights, Contender Series
            continue
        segments, titles = {}, []
        for comp in ev.get("competitions", []):
            detail = fetch_json(f"{core}/{ev['id']}/competitions/{comp['id']}")
            start = parse_espn_date(comp["date"])
            seg = (detail.get("cardSegment") or {}).get("description") or "Main Card"
            segments[seg] = min(segments.get(seg, start), start)
            belt = next((t.get("text") for t in detail.get("types") or [] if "Title" in (t.get("text") or "")), None)
            if not belt:
                continue
            fighters = [c.get("athlete") or {} for c in comp.get("competitors", [])]
            # Same order as the card's billing ("UFC 334: Gane vs. Hokit")
            fighters.sort(key=lambda f: name.find(_ufc_last_name(f)) % 1000)
            division = (comp.get("type") or {}).get("abbreviation") or belt.replace("UFC ", "").replace(" Title", "")
            division = division.replace("W ", "Women's ")
            if "interim" in belt.lower():
                division += " (interim)"
            titles.append((detail.get("matchNumber") or 99, division, fighters, comp))
        if not titles:
            continue
        titles.sort(key=lambda t: t[0])
        main_card = segments.get("Main Card") or min(segments.values())
        main_event = main_card + timedelta(hours=UFC_MAIN_EVENT_DELAY_HOURS)
        short = " + ".join("/".join(_ufc_last_name(f) for f in fighters) for _, _, fighters, _ in titles)
        lines = ["Title fights:"]
        for i, (_, division, fighters, _) in enumerate(titles):
            role = {1: " (main event)", 2: " (co-main)"}.get(titles[i][0], "")
            lines.append(f"• {division}: " + " vs. ".join(f.get("displayName") or "TBA" for f in fighters) + role)
        clock = lambda dt: dt.astimezone(CENTRAL).strftime("%I:%M %p").lstrip("0")
        lines += ["", f"Main event {clock(main_event)} CT (approx.)",
                  " · ".join(f"{seg} {clock(t)} CT" for seg, t in sorted(segments.items(), key=lambda x: x[1], reverse=True))]
        venue = ev["competitions"][0].get("venue") or {}
        where = ", ".join(x for x in (venue.get("fullName"), (venue.get("address") or {}).get("city")) if x)
        if where:
            lines.append(where)
        tv = espn_tv(titles[0][3])
        if tv.endswith("TV TBA"):
            tv = tv_label([UFC_TV])
        events.append(Event(uid=f"ufc-{number.group(1)}", title=f"UFC {number.group(1)}: {short}",
                            start=main_event, location=tv, description="\n".join(lines),
                            duration_hours=1.0, categories=["UFC"]))
    return events


def cfp_shows():
    return [Event(uid=f"cfp-show-{start:%Y%m%d}", title=title, start=start.replace(tzinfo=CENTRAL),
                  duration_hours=minutes / 60, location=tv_label(["ESPN"]), categories=["CFP"])
            for start, minutes, title in CFP_SHOWS]


def other_banners():
    def category(name):
        for key, cat in (("NFL Draft", "NFL"), ("NBA Draft", "NBA"), ("NBA All-Star", "NBA"), ("March Madness", "March Madness"),
                         ("Gold Cup", "USMNT")):
            if key in name:
                return cat
        return "Conf Tournament"

    tv = {"NFL": "ESPN · ABC · NFL Network", "NBA": "ABC · ESPN"}
    return [Event(uid=f"banner-{name.split(' (')[0]}-{first.year}".replace(" ", "-"), title=name,
                  start=first, end=last, description=where,
                  location=tv_label(["NBC · Peacock"]) if "All-Star" in name
                  else tv_label([tv[category(name)]]) if category(name) in tv else "",
                  categories=[category(name)])
            for name, first, last, where in OTHER_BANNERS]


# =============================================================== build

# ---------------------------------------------------------------- FBSchedules times

FBS_TV = {"SECN": "SEC Network", "FOX": "Fox", "FOX network": "Fox", "CBSSN": "CBS Sports Network",
          "ACCN": "ACC Network", "ESPN+": "ESPN+", "TV TBA": "", "TV": "", "TBA": ""}
_CFB_TEAMS = None


def _fbs_norm(name):
    """FBSchedules and ESPN spell schools differently ("Penn St.", "MS State",
    "S. Carolina"); bring both to one form."""
    n = name.lower().replace("&amp;", "&").replace("’", "'").strip()
    n = re.sub(r"^ms\b", "mississippi", n)
    n = re.sub(r"^s\. ", "south ", n)
    n = re.sub(r"^n\. ", "north ", n)
    n = re.sub(r"\bst\.?$", "state", n)
    return re.sub(r"[^a-z0-9&() ]", "", n).strip()


def _cfb_team_names(team_id):
    """Every way to write a college football team's name, normalized."""
    global _CFB_TEAMS
    if _CFB_TEAMS is None:
        _CFB_TEAMS = {}
        data = fetch_json(f"{ESPN}/football/college-football/teams?limit=1000&groups=80")
        for item in (data.get("sports") or [{}])[0].get("leagues", [{}])[0].get("teams", []):
            t = item["team"]
            _CFB_TEAMS[t["id"]] = {_fbs_norm(x) for x in (t.get("location"), t.get("shortDisplayName"),
                                   t.get("abbreviation"), t.get("nickname")) if x}
    return _CFB_TEAMS.get(str(team_id), set())


def fbschedules_week(saturday):
    """[(day, away, home, start or None, tv, window end or None)] from FBSchedules' TV selections page
    for the week ending `saturday`. Empty if the page isn't there or can't be read."""
    url = (f"https://fbschedules.com/college-football-schedule-tv-selections-for-"
           f"{saturday:%B}-{saturday.day}-{saturday.year}/").lower()
    try:
        page = fetch_text(url, retries=2, browser=True)
    except RuntimeError:
        return []
    import html as _html
    games, day = [], None
    eastern = ZoneInfo("America/New_York")
    for line in re.split(r"<br\s*/?>|</p>|</h3>|<p>", page):
        text = _html.unescape(re.sub(r"<[^>]+>", "", line)).strip()
        header = re.match(r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), (\w+)\.? (\d+)$", text)
        if header:
            month = datetime.strptime(header.group(2)[:3], "%b").month
            day = date(saturday.year if month >= saturday.month - 1 else saturday.year + 1, month, int(header.group(3)))
            continue
        game = re.match(r"(.+?) (?:at|vs\.?) (.+?) – (.+)$", text)
        if not (game and day):
            continue
        away, home, rest = game.groups()
        when, _, tv = rest.partition(",")
        when = when.strip()
        at = lambda h, m: datetime(day.year, day.month, day.day, h, m, tzinfo=eastern)
        clock = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*([ap])\w*", when)
        window = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*([ap]m?)?\s*(?:-|–|—|/|or)\s*"
                              r"(\d{1,2})(?::(\d{2}))?\s*([ap])\w*", when)
        start = window_end = None
        if clock:   # "3:30pm"; "TBA" and "TBA 11/1" stay unset
            hour = int(clock.group(1)) % 12 + (12 if clock.group(3) == "p" else 0)
            start = at(hour, int(clock.group(2) or 0))
        elif window:   # "3-4:15pm", "6-7pm", "7 or 7:30pm", "7/7:30pm"
            h2 = int(window.group(4)) % 12 + (12 if window.group(6) == "p" else 0)
            first = (window.group(3) or window.group(6))[0]
            h1 = int(window.group(1)) % 12 + (12 if first == "p" else 0)
            if h1 > h2 and not window.group(3):   # "11-12:30pm"
                h1 -= 12
            start, window_end = at(h1, int(window.group(2) or 0)), at(h2, int(window.group(5) or 0))
        tv = tv.strip()
        # "ESPN/2/ACCN" and "ESPN2/U/CBSSN" are options (ESPN, ESPN2 or ACCN); "CBS/Paramount+" is a simulcast
        tv = re.sub(r"(?<=/)(2|U)(?=/|$)", lambda m: "ESPN" + m.group(1), tv)
        options = [t for t in re.split(r"\s*,\s*|\s+or\s+", tv) if t]
        if len(options) == 1 and re.search(r"/ESPN(2|U)|^ESPN(2|U)?/", options[0]):
            options = options[0].split("/")
        tv = " / ".join(FBS_TV.get(t, t.replace("/", " · ")) for t in options)
        games.append((day, _fbs_norm(away), _fbs_norm(home), start, tv, window_end))
    return games


def clock_ct(when):
    """'2:00 PM' in Central time."""
    t = when.astimezone(CENTRAL)
    return f"{t.hour % 12 or 12}:{t.minute:02d} {'PM' if t.hour >= 12 else 'AM'}"


def fill_times_from_fbschedules(events):
    """Kickoff times (and TV, if ESPN has none) for college football games ESPN
    still has as "time TBA", when FBSchedules already lists them."""
    if not FBSCHEDULES_TIMES:
        return 0
    tba = [e for e in events if "(time TBA)" in e.title and "college-football" in e.uid
           and getattr(e, "day", None) and TODAY <= e.day <= TODAY + timedelta(days=FBSCHEDULES_DAYS_AHEAD)]
    weeks = {}
    for e in tba:
        offset = (5 - e.day.weekday()) % 7 if e.day.weekday() != 6 else -1   # that week's Saturday
        weeks.setdefault(e.day + timedelta(days=offset), []).append(e)
    filled = 0
    for saturday, todo in weeks.items():
        listed = fbschedules_week(saturday)
        for e in todo:
            names = [_cfb_team_names(t) for t in e.team_ids]
            for day, away, home, start, tv, window_end in listed:
                if day != e.day or not start or len(names) != 2:
                    continue
                if window_end and window_end - start > timedelta(minutes=FBSCHEDULES_WINDOW_MINUTES):
                    continue
                if (away in names[0] and home in names[1]) or (away in names[1] and home in names[0]):
                    if window_end:   # held at the start of the window, long enough to cover a late kickoff
                        e.end = window_end + timedelta(hours=e.duration_hours)
                        e.title = e.title.replace(" (time TBA)", " (est.)")
                        note = (f"Kickoff window {clock_ct(start)}–{clock_ct(window_end)} CT (FBSchedules); "
                                "held at the earliest time until the exact kickoff is announced.")
                    else:
                        e.end = None
                        e.title = e.title.replace(" (time TBA)", "")
                        note = "Kickoff time from FBSchedules (ESPN still lists it as TBA)."
                    e.start = start
                    if tv and e.location.endswith("TV TBA"):
                        e.location = tv_label([tv])
                    e.description = f"{e.description}\n{note}" if e.description else note
                    filled += 1
                    break
    return filled


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else "site"
    os.makedirs(out_dir, exist_ok=True)

    # Order matters: when the same game comes from two places, the first one wins
    # (e.g. an Astros ALCS game keeps its "ALCS Game 3" title, and a Texans
    # Thursday game is filed under the Texans rather than the NFL).
    sources = [mlb_postseason, nba_postseason, nhl_postseason, pro_team_games, nba_regular_season, nfl_games, college_football,
               march_basketball, early_season_tournaments, college_basketball, college_baseball_postseason, usmnt, european_soccer, tcu_games, golf_banners, tennis, horse_races, ufc_title_cards, cfp_shows, other_banners]
    def last_day(e):
        """The Central-time day an event happens on (its last day, for a banner)."""
        return (e.end or e.start) if e.all_day else e.start.astimezone(CENTRAL).date()

    seen, events = set(), []
    for source in sources:
        found = source()  # any failure stops the run, so yesterday's file stays up
        kept = 0
        for e in found:
            if e.uid in seen or last_day(e) < TODAY:   # gone after midnight
                continue
            seen.add(e.uid)
            emoji = EMOJI.get(e.categories[0]) if e.categories else None
            if emoji:
                e.title = f"{emoji} {e.title}"
            events.append(e)
            kept += 1
        print(f"{source.__name__:16} {kept:4} events")

    # A listed injury-rule player who's no longer on that team's roster (traded,
    # waived): flag it on the calendar so the rule gets updated. Every listed
    # player on every team is checked each run, whether or not that team has a
    # game on the calendar.
    for team, names in nba_rule_players().items():
        nba_listed_ids(team, names)
    teams = {int(t["team"]["id"]): t["team"]["name"] for t in (fetch_json(f"{ESPN}/basketball/nba/teams")
             .get("sports") or [{}])[0].get("leagues", [{}])[0].get("teams", [])} if NBA_INJURY_WARNINGS else {}
    for name, team in NBA_INJURY_WARNINGS:
        for other in teams:   # where he is now
            nba_listed_ids(other, [])
        now = next((teams[t] for t, r in _NBA_ROSTERS.items() if t != team and _player_key(name) in r), None)
        where = f"now on the {now}" if now else "not on any NBA roster"
        events.append(Event(uid=f"nba-injury-list-{_player_key(name).replace(' ', '-')}-{team}",
                            title=f"⚠️ Check NBA injury lists: {name} isn't on the {teams.get(team, team)} roster ({where})",
                            start=TODAY, description="He no longer counts for that team's injury rule until the rule is updated.",
                            categories=["NBA"]))
        print(f"NBA injury list warning: {name} not on team {team}")
    for e, reason in NBA_INJURY_REMOVED:
        print(f"{'NBA injury':16} removed {e.title} ({reason})")

    # Hand-entered kickoff times for games ESPN still has as "time TBA".
    for game_id, start, tv, _source in TIME_OVERRIDES:
        for e in events:
            if e.uid.endswith(f"-{game_id}") and "(time TBA)" in e.title:
                e.start, e.end = start, None
                e.title = e.title.replace(" (time TBA)", "")
                if tv and e.location.endswith("TV TBA"):
                    e.location = tv_label([tv])

    filled = fill_times_from_fbschedules(events)
    if filled:
        print(f"{'FBSchedules':16} {filled:4} kickoff times ESPN doesn't have yet")

    # On College Football Week Saturdays, "time TBA" games go at 11:58-11:59 PM
    # instead of all-day, so the week banner is the only all-day item (on top) and
    # the TBA games sit at the bottom of the day. They move to their real time
    # once it's announced.
    banner_days = {e.start for e in events if e.categories == ["CFB Week"]}
    moved = 0
    for e in events:
        if e.all_day and "(time TBA)" in e.title and e.start in banner_days:
            e.start = datetime(e.start.year, e.start.month, e.start.day, 23, 58, tzinfo=CENTRAL)
            e.end = e.start + timedelta(minutes=1)
            moved += 1
    if moved:
        print(f"{'TBA at 11:58 PM':16} {moved:4} games on week-banner Saturdays")

    # Matchup first: "🏀 NBA Cup Quarterfinal: Knicks @ Celtics" -> "🏀 Knicks @ Celtics",
    # with "NBA Cup Quarterfinal" as the first line of the notes, so the teams are what
    # shows on the calendar. Done last, after every rule that reads the titles.
    flipped = 0
    for e in events:
        head, _, rest = e.title.partition(" ")
        if head.isalnum() or e.title.startswith("⚠️"):
            continue
        label, sep, matchup = rest.partition(": ")
        if sep and re.search(r" vs\.? | @ |/", matchup):
            e.title = f"{head} {matchup}"
            matchup_first(e, label)
            flipped += 1
    print(f"{'Matchup first':16} {flipped:4} titles")

    if len(events) < 50:
        raise SystemExit(f"Only {len(events)} events; something is wrong, not publishing.")
    write_ics(os.path.join(out_dir, "sports.ics"), events, CALENDAR_NAME,
              "Personal sports calendar. Updates every 4 hours. "
              f"NFL seeds from: {NFL_SEED_SOURCE}. College football ranks from: {CFB_RANK_SOURCE}. "
              f"TCU baseball ranks from: {BASEBALL_RANK_SOURCE}.")
    print(f"Wrote {len(events)} events to {out_dir}/sports.ics")
    # Save this week's NFL seeds so the rest of the week's runs reuse them.
    if _NFL_SEEDS and "standings feed" not in NFL_SEED_SOURCE:
        as_of = NFL_SEED_SOURCE.rsplit(" as of ", 1)[-1]
        with open(os.path.join(out_dir, "nfl_seeds.json"), "w", encoding="utf-8") as f:
            json.dump({"week_of": NFL_SEED_WEEK, "as_of": as_of, "seeds": _NFL_SEEDS}, f, indent=1)
        print(f"NFL seeds for the week of {NFL_SEED_WEEK} (as of {as_of})")
    # Save the locked AP poll so the rest of the week's runs reuse it.
    if CFB_RANK_SAVE:
        with open(os.path.join(out_dir, "cfb_ranks.json"), "w", encoding="utf-8") as f:
            json.dump(CFB_RANK_SAVE, f, indent=1)
    print(f"College football ranks: {CFB_RANK_SOURCE}")


if __name__ == "__main__":
    main()
