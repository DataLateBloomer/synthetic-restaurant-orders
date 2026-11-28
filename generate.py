#!/usr/bin/env python3
"""Generate a synthetic order history for a fictional casual-dining restaurant.

Every value this script writes comes from the constants and rules in this file
plus a seeded random number generator. It reads no input data.

Outputs (CSV, UTF-8):
    menu_items.csv       one row per menu item
    order_details.csv    one row per item sold; rows sharing an order_id are one order
    data_dictionary.csv  column descriptions

By default the files carry the data-quality problems a real point-of-sale
export tends to have (blanks, duplicates, mixed formats, an untidy menu list).
Pass --clean to leave them out; the orders underneath are the same either way.

Standard library only. Example:
    python generate.py --out data
    python generate.py --out data --clean
    python generate.py --out data --start 2024-01-01 --end 2025-12-31 --orders-per-day 110 --seed 42
"""

import argparse
import csv
import math
import random
from bisect import bisect
from datetime import date, timedelta
from itertools import accumulate
from pathlib import Path

# --------------------------------------------------------------------------
# Menu
# --------------------------------------------------------------------------

STARTERS, BURGERS, PIZZA, PASTA, BOWLS, MAINS, SIDES, DESSERTS, DRINKS = (
    "Starters", "Burgers & Sandwiches", "Pizza", "Pasta", "Bowls & Salads",
    "Mains", "Sides", "Desserts", "Beverages",
)
ENTREE_CATEGORIES = (BURGERS, PIZZA, PASTA, BOWLS, MAINS)


class Item:
    """A menu item plus the demand parameters that drive how often it sells.

    weight  baseline popularity relative to the other items it competes with
    trend   compound change in popularity per month (0.02 = +2% a month)
    season  seasonal swing; positive peaks in July, negative peaks in January
    launch  months after the start date that the item joins the menu (0 = from day one)
    retire  months after the start date that the item leaves the menu (0 = never)
    """

    __slots__ = ("id", "name", "category", "price", "weight", "trend", "season", "launch", "retire")

    def __init__(self, id, name, category, price, weight, trend=0.0, season=0.0, launch=0, retire=0):
        self.id, self.name, self.category, self.price = id, name, category, price
        self.weight, self.trend, self.season = weight, trend, season
        self.launch, self.retire = launch, retire


MENU = [
    Item(1001, "Garlic Bread", STARTERS, 5.50, 8.0),
    Item(1002, "Tomato Basil Soup", STARTERS, 6.50, 3.2, season=-0.45),
    Item(1003, "Crispy Calamari", STARTERS, 10.95, 3.4),
    Item(1004, "Buffalo Chicken Wings", STARTERS, 9.95, 6.0),
    Item(1005, "Loaded Nachos", STARTERS, 9.50, 4.4),
    Item(1006, "Tomato Bruschetta", STARTERS, 7.50, 2.4, season=0.20),
    Item(1007, "Mozzarella Sticks", STARTERS, 7.95, 3.4),

    Item(2001, "Classic Beef Burger", BURGERS, 12.50, 9.0),
    Item(2002, "Bacon Cheeseburger", BURGERS, 14.50, 7.4),
    Item(2003, "Crispy Chicken Burger", BURGERS, 12.95, 6.4, trend=0.006),
    Item(2004, "Spicy Bean Burger", BURGERS, 11.50, 2.2, trend=0.008),
    Item(2005, "Grilled Chicken Club", BURGERS, 11.95, 4.0),
    Item(2006, "Pulled Pork Sandwich", BURGERS, 12.95, 3.0),
    Item(2007, "Mushroom Swiss Burger", BURGERS, 13.95, 2.4, trend=-0.030),

    Item(3001, "Margherita Pizza", PIZZA, 12.00, 7.0),
    Item(3002, "Pepperoni Pizza", PIZZA, 14.00, 8.0),
    Item(3003, "BBQ Chicken Pizza", PIZZA, 15.50, 4.0),
    Item(3004, "Four Cheese Pizza", PIZZA, 14.50, 2.5, trend=-0.008),
    Item(3005, "Garden Veggie Pizza", PIZZA, 13.50, 2.0),
    Item(3006, "Hot Honey Salami Pizza", PIZZA, 15.95, 4.6, trend=0.010, launch=14),

    Item(4001, "Spaghetti Bolognese", PASTA, 13.50, 5.5),
    Item(4002, "Creamy Mushroom Fettuccine", PASTA, 13.95, 3.5),
    Item(4003, "Penne Arrabbiata", PASTA, 11.95, 2.2),
    Item(4004, "Seafood Linguine", PASTA, 17.95, 2.4),
    Item(4005, "Baked Lasagna", PASTA, 14.50, 4.0, season=-0.15),

    Item(5001, "Chicken Caesar Salad", BOWLS, 11.95, 4.5, season=0.20),
    Item(5002, "Greek Salad", BOWLS, 9.95, 2.0, season=0.25),
    Item(5003, "Chicken Burrito Bowl", BOWLS, 12.95, 3.4, trend=0.025),
    Item(5004, "Teriyaki Salmon Bowl", BOWLS, 15.95, 2.5, trend=0.010),
    Item(5005, "Falafel Grain Bowl", BOWLS, 11.95, 2.6, trend=0.015, launch=5),

    Item(6001, "Grilled Salmon Fillet", MAINS, 19.95, 3.5),
    Item(6002, "Ribeye Steak", MAINS, 27.95, 3.0),
    Item(6003, "Half Roast Chicken", MAINS, 16.95, 3.0),
    Item(6004, "Beer-Battered Fish & Chips", MAINS, 15.50, 3.6),
    Item(6005, "Vegetable Stir-Fry", MAINS, 12.50, 1.3, trend=-0.015),
    Item(6006, "Slow-Cooked Lamb Shank", MAINS, 22.50, 1.2, season=-0.30),
    Item(6007, "Pan-Seared Duck Breast", MAINS, 24.50, 1.1, retire=8),

    Item(7001, "Seasoned Fries", SIDES, 4.50, 1.0),
    Item(7002, "Sweet Potato Fries", SIDES, 5.25, 1.0, trend=0.015),
    Item(7003, "Onion Rings", SIDES, 4.95, 1.0),
    Item(7004, "Side Salad", SIDES, 4.25, 1.0, season=0.15),
    Item(7005, "Coleslaw", SIDES, 3.25, 1.0),
    Item(7006, "Steamed Vegetables", SIDES, 4.50, 1.0),

    Item(8001, "Chocolate Fudge Brownie", DESSERTS, 6.50, 5.0),
    Item(8002, "New York Cheesecake", DESSERTS, 6.95, 4.5),
    Item(8003, "Tiramisu", DESSERTS, 7.25, 4.0),
    Item(8004, "Ice Cream Sundae", DESSERTS, 5.50, 3.5, season=0.40),
    Item(8005, "Apple Crumble", DESSERTS, 6.25, 2.2, season=-0.50),

    Item(9001, "Fountain Soda", DRINKS, 2.95, 1.0),
    Item(9002, "Fresh Lemonade", DRINKS, 3.75, 1.0, season=0.35),
    Item(9003, "Iced Tea", DRINKS, 3.25, 1.0, season=0.40),
    Item(9004, "Sparkling Water", DRINKS, 2.75, 1.0),
    Item(9005, "Orange Juice", DRINKS, 3.95, 1.0),
    Item(9006, "Espresso", DRINKS, 2.75, 1.0),
    Item(9007, "Cappuccino", DRINKS, 3.95, 1.0, season=-0.15),
    Item(9008, "Vanilla Milkshake", DRINKS, 5.95, 1.0, trend=0.010, season=0.20),
    Item(9009, "Draft Beer", DRINKS, 6.50, 1.0),
    Item(9010, "House Wine (Glass)", DRINKS, 8.50, 1.0),
    Item(9011, "Hot Chocolate", DRINKS, 3.95, 1.0, season=-0.70),
]

(GARLIC_BREAD, SOUP, CALAMARI, WINGS, NACHOS, BRUSCHETTA, MOZZ_STICKS) = range(1001, 1008)
(PULLED_PORK,) = (2006,)
(SALMON, RIBEYE, ROAST_CHICKEN, FISH_CHIPS, STIR_FRY, LAMB) = range(6001, 6007)
(FRIES, SWEET_FRIES, RINGS, SIDE_SALAD, SLAW, VEG) = range(7001, 7007)
(BROWNIE, CHEESECAKE, TIRAMISU, SUNDAE, CRUMBLE) = range(8001, 8006)
(SODA, LEMONADE, ICED_TEA, SPARKLING, JUICE, ESPRESSO, CAPPUCCINO, MILKSHAKE,
 BEER, WINE, HOT_CHOC) = range(9001, 9012)

# --------------------------------------------------------------------------
# Demand rules. Tuples indexed by daypart are (lunch, afternoon, dinner, late).
# --------------------------------------------------------------------------

LUNCH, AFTERNOON, DINNER, LATE = range(4)
AFTERNOON_FROM, DINNER_FROM, LATE_FROM = 14 * 60 + 30, 17 * 60, 21 * 60  # minutes after midnight

OPEN = 11 * 60
LAST_ORDER = 21 * 60 + 45          # Sunday to Thursday
LAST_ORDER_FRI_SAT = 22 * 60 + 45

# How each entree category's appeal shifts through the day.
ENTREE_DAYPART = {
    BURGERS: (1.35, 1.00, 0.85, 1.00),
    PIZZA:   (0.85, 0.90, 1.15, 1.30),
    PASTA:   (0.85, 0.70, 1.20, 0.80),
    BOWLS:   (1.50, 1.00, 0.60, 0.40),
    MAINS:   (0.45, 0.50, 1.60, 0.70),
}

# Chance a guest adds a side to their entree, and which side. Keyed by category,
# with per-item entries taking precedence.
SIDE_RULES = {
    BURGERS: (0.70, {FRIES: 60, SWEET_FRIES: 16, RINGS: 14, SLAW: 6, SIDE_SALAD: 4}),
    PIZZA:   (0.12, {SIDE_SALAD: 50, FRIES: 30, RINGS: 20}),
    PASTA:   (0.15, {SIDE_SALAD: 70, VEG: 30}),
    BOWLS:   (0.08, {FRIES: 40, SWEET_FRIES: 40, SIDE_SALAD: 20}),
    MAINS:   (0.50, {FRIES: 30, SIDE_SALAD: 28, VEG: 24, RINGS: 10, SLAW: 8}),
    PULLED_PORK:   (0.74, {SLAW: 45, FRIES: 40, SWEET_FRIES: 10, RINGS: 5}),
    RIBEYE:        (0.72, {FRIES: 42, RINGS: 20, SIDE_SALAD: 20, VEG: 18}),
    SALMON:        (0.55, {VEG: 50, SIDE_SALAD: 40, FRIES: 10}),
    ROAST_CHICKEN: (0.60, {FRIES: 40, SLAW: 25, VEG: 20, SIDE_SALAD: 15}),
    FISH_CHIPS:    (0.22, {SLAW: 65, SIDE_SALAD: 35}),
    STIR_FRY:      (0.06, {SIDE_SALAD: 60, FRIES: 40}),
    LAMB:          (0.50, {VEG: 60, SIDE_SALAD: 25, FRIES: 15}),
}

DRINK_DAYPART = {
    SODA:       (30, 12, 20, 12),
    LEMONADE:   (10, 8, 5, 3),
    ICED_TEA:   (11, 8, 4, 2),
    SPARKLING:  (8, 6, 8, 5),
    JUICE:      (5, 5, 1.5, 1),
    ESPRESSO:   (4, 12, 3, 4),
    CAPPUCCINO: (6, 24, 2.5, 3),
    MILKSHAKE:  (5, 9, 3, 4),
    BEER:       (9, 7, 26, 36),
    WINE:       (4, 4, 24, 28),
    HOT_CHOC:   (1.5, 5, 0.8, 1.5),
}

# What a guest drinks leans on what they are eating.
DRINK_AFFINITY = {
    BURGERS: {SODA: 1.8, MILKSHAKE: 2.2, BEER: 1.4},
    PIZZA:   {SODA: 1.5, BEER: 1.8},
    PASTA:   {WINE: 2.5, SPARKLING: 1.4},
    MAINS:   {WINE: 2.2, BEER: 1.3},
    BOWLS:   {LEMONADE: 1.8, ICED_TEA: 1.8, SPARKLING: 1.8, JUICE: 1.3},
}

# Shared starters and desserts lean on the entrees already on the table.
STARTER_AFFINITY = {
    BURGERS: {WINGS: 1.7, NACHOS: 1.5, MOZZ_STICKS: 1.4},
    PIZZA:   {GARLIC_BREAD: 1.9, MOZZ_STICKS: 1.4},
    PASTA:   {GARLIC_BREAD: 2.0, BRUSCHETTA: 1.8},
    BOWLS:   {SOUP: 1.4, BRUSCHETTA: 1.3},
    MAINS:   {CALAMARI: 1.9, SOUP: 1.5},
}
DESSERT_AFFINITY = {
    BURGERS: {BROWNIE: 1.5, SUNDAE: 1.6},
    PIZZA:   {TIRAMISU: 1.6},
    PASTA:   {TIRAMISU: 2.2},
    MAINS:   {CHEESECAKE: 1.4, CRUMBLE: 1.4},
}
BAR_SNACKS = (WINGS, NACHOS, MOZZ_STICKS)          # favoured late, and they pull beer
AFTER_DESSERT_COFFEE = {ESPRESSO: 55, CAPPUCCINO: 40, HOT_CHOC: 5}
CAFE_NIBBLES = {FRIES: 35, GARLIC_BREAD: 25, MOZZ_STICKS: 20, NACHOS: 20}

P_ENTREE = (0.95, 0.90, 0.96, 0.80)         # guest orders an entree (else a starter as their dish)
P_STARTER_TABLE = (0.16, 0.14, 0.44, 0.34)  # table shares starters
P_DRINK = (0.68, 0.78, 0.84, 0.90)          # guest orders a drink
P_SECOND_DRINK = (0.05, 0.04, 0.22, 0.32)   # scaled up for beer/wine, down for the rest
P_DESSERT_TABLE = (0.13, 0.22, 0.34, 0.24)  # table orders desserts
P_COFFEE = (0.22, 0.10, 0.30, 0.22)         # coffee with a dessert
# Share of visits that are not a meal: coffee-and-cake by day, drinks at night.
P_LIGHT_VISIT = (0.04, 0.45, 0.04, 0.35)

# Party-size mix as (size, weight). "Busy" covers Saturday, Sunday and Friday evening.
PARTY_MEAL = {
    (LUNCH, False):     ((1, 34), (2, 38), (3, 13), (4, 10), (5, 3), (6, 2)),
    (LUNCH, True):      ((1, 14), (2, 38), (3, 18), (4, 20), (5, 6), (6, 4)),
    (AFTERNOON, False): ((1, 36), (2, 40), (3, 13), (4, 9), (5, 2)),
    (AFTERNOON, True):  ((1, 22), (2, 40), (3, 17), (4, 15), (5, 4), (6, 2)),
    (DINNER, False):    ((1, 12), (2, 46), (3, 15), (4, 17), (5, 5), (6, 3), (7, 1), (8, 1)),
    (DINNER, True):     ((1, 6), (2, 43), (3, 14), (4, 20), (5, 6), (6, 5), (7, 2), (8, 2),
                         (10, 1), (12, 1)),
    (LATE, False):      ((1, 25), (2, 45), (3, 15), (4, 15)),
    (LATE, True):       ((1, 15), (2, 45), (3, 18), (4, 16), (5, 4), (6, 2)),
}
PARTY_LIGHT = ((1, 40), (2, 42), (3, 11), (4, 7))

# Order-time mix per day type: (share, "n", mean, sd) is a normal peak and
# (share, "u", from, to) a flat stretch, all in minutes after midnight.
ARRIVALS = {
    "weekday":  ((0.40, "n", 755, 42), (0.10, "u", 855, 1020), (0.46, "n", 1140, 58), (0.04, "u", 1260, 1305)),
    "friday":   ((0.32, "n", 758, 45), (0.09, "u", 855, 1020), (0.49, "n", 1165, 68), (0.10, "u", 1260, 1365)),
    "saturday": ((0.29, "n", 780, 55), (0.13, "u", 870, 1020), (0.47, "n", 1170, 72), (0.11, "u", 1260, 1365)),
    "sunday":   ((0.42, "n", 785, 60), (0.15, "u", 870, 1020), (0.40, "n", 1110, 60), (0.03, "u", 1230, 1305)),
}
DAY_TYPE = ("weekday", "weekday", "weekday", "weekday", "friday", "saturday", "sunday")

# Daily volume multipliers; each set averages 1.0 so --orders-per-day stays the baseline.
DOW_VOLUME = (0.75, 0.79, 0.87, 0.96, 1.24, 1.34, 1.05)   # Monday first
MONTH_VOLUME = (0.90, 0.93, 0.97, 1.00, 1.04, 1.06, 1.05, 1.02, 0.98, 0.99, 1.00, 1.06)
ANNUAL_GROWTH = 0.07
DAILY_NOISE_SD = 0.08


def nth_weekday(year, month, weekday, n):
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def special_days(year):
    """Volume multipliers for calendar days that do not behave like their weekday. 0 = closed."""
    return {
        date(year, 1, 1): 0.70,
        date(year, 2, 14): 1.35,
        nth_weekday(year, 5, 6, 2): 1.45,    # Mother's Day
        nth_weekday(year, 6, 6, 3): 1.20,    # Father's Day
        date(year, 7, 4): 0.80,
        nth_weekday(year, 11, 3, 4): 0.0,    # Thanksgiving
        date(year, 12, 24): 0.60,
        date(year, 12, 25): 0.0,
        date(year, 12, 31): 1.30,
    }


def popularity(item, month_idx, cal_month):
    """Trend, seasonality and launch ramp for one item in one month. 0 = not on the menu that month."""
    age = month_idx - item.launch
    if age < 0 or (item.retire and month_idx >= item.retire):
        return 0.0
    factor = min(4.0, max(0.25, (1 + item.trend) ** age))
    factor *= max(0.1, 1 + item.season * math.cos(2 * math.pi * (cal_month - 7) / 12))
    if item.launch and age < 2:
        factor *= (0.55, 0.80)[age]      # a new item takes a couple of months to find its level
    return factor


def daypart_of(minute):
    if minute < AFTERNOON_FROM:
        return LUNCH
    if minute < DINNER_FROM:
        return AFTERNOON
    if minute < LATE_FROM:
        return DINNER
    return LATE


class Restaurant:
    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.by_id = {item.id: item for item in MENU}
        self.by_category = {}
        for item in MENU:
            self.by_category.setdefault(item.category, []).append(item)
        self.entrees = [item for item in MENU if item.category in ENTREE_CATEGORIES]
        self._tables = {}

    # -- weighted choice, with the cumulative weights cached per situation --

    def _choose(self, key, weigh):
        table = self._tables.get(key)
        if table is None:
            pairs = [(item, w) for item, w in weigh() if w > 0]
            table = ([item for item, _ in pairs], list(accumulate(w for _, w in pairs)))
            self._tables[key] = table
        pool, cumulative = table
        return pool[min(bisect(cumulative, self.rng.random() * cumulative[-1]), len(pool) - 1)]

    def _choose_from(self, key, weights, month_idx, cal_month):
        return self._choose(key, lambda: [
            (self.by_id[i], w * popularity(self.by_id[i], month_idx, cal_month))
            for i, w in weights.items()])

    def _party(self, mix):
        sizes, weights = zip(*mix)
        return self.rng.choices(sizes, weights)[0]

    # -- item picks --

    def entree(self, m, cal, dp):
        return self._choose(("entree", m, dp), lambda: [
            (i, i.weight * ENTREE_DAYPART[i.category][dp] * popularity(i, m, cal))
            for i in self.entrees])

    def side_for(self, m, cal, entree):
        rule_key = entree.id if entree.id in SIDE_RULES else entree.category
        chance, weights = SIDE_RULES[rule_key]
        if self.rng.random() >= chance:
            return None
        return self._choose_from(("side", m, rule_key), weights, m, cal)

    def drink(self, m, cal, dp, eating=None, bar_snacks=False):
        def weigh():
            boost = DRINK_AFFINITY.get(eating, {})
            for i in self.by_category[DRINKS]:
                w = DRINK_DAYPART[i.id][dp] * boost.get(i.id, 1.0) * popularity(i, m, cal)
                yield i, w * 1.7 if bar_snacks and i.id == BEER else w
        return self._choose(("drink", m, dp, eating, bar_snacks), weigh)

    def starter(self, m, cal, dp, table_categories):
        def weigh():
            for i in self.by_category[STARTERS]:
                w = i.weight * popularity(i, m, cal)
                for category in table_categories:
                    w *= STARTER_AFFINITY.get(category, {}).get(i.id, 1.0)
                yield i, w * 1.6 if dp == LATE and i.id in BAR_SNACKS else w
        return self._choose(("starter", m, dp == LATE, table_categories), weigh)

    def dessert(self, m, cal, table_categories):
        def weigh():
            for i in self.by_category[DESSERTS]:
                w = i.weight * popularity(i, m, cal)
                for category in table_categories:
                    w *= DESSERT_AFFINITY.get(category, {}).get(i.id, 1.0)
                yield i, w
        return self._choose(("dessert", m, table_categories), weigh)

    # -- whole orders: each returns the list of items on one ticket --

    def meal(self, m, cal, dp, busy):
        rng = self.rng
        party = self._party(PARTY_MEAL[dp, busy])
        entrees = [self.entree(m, cal, dp) if rng.random() < P_ENTREE[dp] else None
                   for _ in range(party)]
        on_table = frozenset(e.category for e in entrees if e)

        starters = []
        table_chance = P_STARTER_TABLE[dp] * (0.75 if party == 1 else 1.0 if party == 2 else 1.15)
        if rng.random() < table_chance:
            extra = sum(rng.random() < 0.5 for _ in range((party - 1) // 2))
            starters = [self.starter(m, cal, dp, on_table) for _ in range(1 + extra)]

        food = []
        for e in entrees:
            if e is None:
                food.append(self.starter(m, cal, dp, on_table))
                continue
            food.append(e)
            side = self.side_for(m, cal, e)
            if side:
                food.append(side)

        bar_snacks = any(s.id in BAR_SNACKS for s in starters)
        drinks = []
        for e in entrees:
            if rng.random() < P_DRINK[dp]:
                d = self.drink(m, cal, dp, e.category if e else None, bar_snacks)
                drinks.append(d)
                if rng.random() < P_SECOND_DRINK[dp] * (1.6 if d.id in (BEER, WINE) else 0.5):
                    drinks.append(d)

        afters = []
        if rng.random() < P_DESSERT_TABLE[dp]:
            for _ in range(max(1, sum(rng.random() < 0.55 for _ in range(party)))):
                afters.append(self.dessert(m, cal, on_table))
                if rng.random() < P_COFFEE[dp]:
                    afters.append(self._choose_from(("coffee", m), AFTER_DESSERT_COFFEE, m, cal))

        return drinks + starters + food + afters

    def cafe_visit(self, m, cal, dp):
        rng = self.rng
        items = []
        for _ in range(self._party(PARTY_LIGHT)):
            if rng.random() < 0.96:
                items.append(self.drink(m, cal, dp))
            if rng.random() < 0.52:
                items.append(self.dessert(m, cal, frozenset()))
        if rng.random() < 0.14:
            items.append(self._choose_from(("nibble", m), CAFE_NIBBLES, m, cal))
        return items or [self.drink(m, cal, dp)]

    def drinks_visit(self, m, cal, dp, busy):
        rng = self.rng
        party = self._party(PARTY_MEAL[LATE, busy])
        starters = []
        if rng.random() < 0.55:
            starters = [self.starter(m, cal, LATE, frozenset())
                        for _ in range(1 + (party > 2 and rng.random() < 0.5))]
        bar_snacks = any(s.id in BAR_SNACKS for s in starters)
        drinks = []
        for _ in range(party):
            d = self.drink(m, cal, dp, None, bar_snacks)
            drinks.append(d)
            if rng.random() < 0.45:
                drinks.append(d)
        afters = [self.dessert(m, cal, frozenset())] if rng.random() < 0.12 else []
        return drinks + starters + afters

    def order(self, m, cal, dp, busy):
        if self.rng.random() < P_LIGHT_VISIT[dp]:
            if dp in (LUNCH, AFTERNOON):
                return self.cafe_visit(m, cal, dp)
            return self.drinks_visit(m, cal, dp, busy)
        return self.meal(m, cal, dp, busy)

    # -- a day of trading --

    def order_count(self, day, baseline, days_in):
        expected = (baseline * DOW_VOLUME[day.weekday()] * MONTH_VOLUME[day.month - 1]
                    * (1 + ANNUAL_GROWTH) ** (days_in / 365.25)
                    * special_days(day.year).get(day, 1.0)
                    * math.exp(self.rng.gauss(0, DAILY_NOISE_SD)))
        roll = self.rng.random()
        if roll < 0.020:
            expected *= self.rng.uniform(0.60, 0.80)     # washout: weather, roadworks
        elif roll < 0.035:
            expected *= self.rng.uniform(1.20, 1.40)     # local event
        if expected <= 0:
            return 0
        # Normal approximation to a Poisson count; fine at these volumes.
        return max(0, round(self.rng.gauss(expected, math.sqrt(expected))))

    def order_second(self, day_type, last_order):
        """Second of the day an order is placed, inside opening hours."""
        rng = self.rng
        profile = ARRIVALS[day_type]
        shares = [p[0] for p in profile]
        while True:
            _, kind, a, b = rng.choices(profile, shares)[0]
            minute = rng.gauss(a, b) if kind == "n" else rng.uniform(a, b)
            if OPEN <= minute < last_order:
                return int(minute * 60)

    def day(self, day, month_idx, count):
        """Yield (second_of_day, items) for each order on one day, in time order."""
        weekday = day.weekday()
        last_order = LAST_ORDER_FRI_SAT if weekday in (4, 5) else LAST_ORDER
        for second in sorted(self.order_second(DAY_TYPE[weekday], last_order) for _ in range(count)):
            # Jitter the clock so dayparts blur into each other instead of switching on the minute.
            dp = daypart_of(second / 60 + self.rng.gauss(0, 20))
            busy = weekday in (5, 6) or (weekday == 4 and dp >= DINNER)
            yield second, self.order(month_idx, day.month, dp, busy)


# --------------------------------------------------------------------------
# Output
# --------------------------------------------------------------------------

DATA_DICTIONARY = [
    ("menu_items", "menu_item_id", "integer", "Identifier of a menu item. Primary key."),
    ("menu_items", "item_name", "text", "Name of the dish or drink as printed on the menu."),
    ("menu_items", "category", "text", "Menu section the item is listed under."),
    ("menu_items", "price", "decimal", "List price of one unit, in US dollars, before tax and tip."),
    ("order_details", "order_details_id", "integer",
     "Identifier of one line: a single unit of a single item. Primary key."),
    ("order_details", "order_id", "integer",
     "Identifier of the order (one table's ticket). Lines sharing an order_id were ordered together; "
     "an item ordered twice appears as two lines."),
    ("order_details", "order_date", "date", "Calendar date the order was placed ({date_format})."),
    ("order_details", "order_time", "time",
     "Local time the order was placed ({time_format}). The same for every line of an order."),
    ("order_details", "item_id", "integer", "The item sold. Foreign key to menu_items.menu_item_id."),
]


def format_iso(day, second):
    return day.isoformat(), f"{second // 3600:02d}:{second % 3600 // 60:02d}:{second % 60:02d}"


def format_us(day, second):
    hour = second // 3600
    clock = f"{(hour - 1) % 12 + 1}:{second % 3600 // 60:02d}:{second % 60:02d} {'AM' if hour < 12 else 'PM'}"
    return f"{day.month}/{day.day}/{day.year % 100:02d}", clock


def format_us_long(day, second):
    return day.strftime("%m/%d/%Y"), format_us(day, second)[1]


# --------------------------------------------------------------------------
# Data-quality problems, each with the kind of cause a real export has.
# They are applied to finished rows using a separate random stream, so --clean
# writes exactly the same orders without them.
# --------------------------------------------------------------------------

P_BLANK_ITEM = 0.0025        # line rung up as an open item, so no item_id was recorded
P_BLANK_TIME = 0.0015        # order keyed in after the fact, so no time was recorded
P_RESEND_DAY = 1 / 60        # day on which a sync retry sent a block of lines twice
RESEND_BLOCK = (40, 200)     # lines in a re-sent block
STRAY_DATE_DAYS = 10         # days a software update wrote dates in another format before it was patched
STRAY_TIME_DAYS = 21         # days one handheld wrote times in another format ...
STRAY_TIME_SHARE = 0.30      # ... and the share of orders that went through it
CLOCK_RESET_ORDERS = 30      # orders stamped after the till's clock fell back to its factory date
CLOCK_RESET_DATE = date(2000, 1, 1)

# The menu list is kept by hand, and it shows. An item taken off the menu is
# also deleted from the list, although its past sales stay in order_details.
MENU_SLIPS = {
    5002: {"item_name": " Greek Salad"},
    8003: {"item_name": "Tiramisu "},
    2005: {"category": "Burgers and Sandwiches"},
    3004: {"category": "PIZZA"},
    9005: {"category": "beverages"},
    8005: {"category": "Desserts "},
    4004: {"price": "$17.95"},
    6002: {"price": "$27.95"},
}
MENU_LISTED_TWICE = (7001, "Seasoned fries")     # entered a second time, capitalised differently


class Mess:
    def __init__(self, seed, start, end, us_datetime):
        self.rng = random.Random(seed * 7919 + 1)
        self.base, self.stray = (format_us, format_iso) if us_datetime else (format_iso, format_us_long)
        self.counts = dict.fromkeys((
            "with a blank item_id", "with a blank order_time", "sent twice (exact duplicate rows)",
            "with the date in another format", "with the time in another format",
            "stamped by a reset clock", "selling an item missing from menu_items"), 0)
        self._taken = set()
        span = (end - start).days + 1
        # Start between the 5th and 18th so the run includes a day number above 12,
        # which is what tells month-first dates from day-first ones.
        self.stray_date_days = self._run(start, span, STRAY_DATE_DAYS, lambda d: 5 <= d.day <= 18)
        self.stray_time_days = self._run(start, span, STRAY_TIME_DAYS)
        self.reset_days = self._run(start, span, 1, lambda d: special_days(d.year).get(d, 1.0) > 0)
        self._reset = None

    def _run(self, start, span, length, suits=lambda d: True):
        """A run of consecutive days, clear of the runs already chosen when the date range allows."""
        for _ in range(200):
            first = start + timedelta(days=self.rng.randint(0, max(0, span - length)))
            run = {first + timedelta(days=i) for i in range(length)}
            if suits(first) and not run & self._taken:
                break
        self._taken |= run
        return run

    def begin_day(self, day, seconds):
        """Place the clock reset within the day, if this is the day it happens."""
        self._reset = None
        if day in self.reset_days and seconds:
            first = self.rng.randrange(max(1, len(seconds) - CLOCK_RESET_ORDERS))
            # The clock restarts from midnight when the till boots; the first order follows minutes later.
            self._reset = (first, seconds[first] - self.rng.randint(60, 600))

    def stamp(self, day, index, second, lines):
        """Date and time of one order as the export wrote them."""
        counts = self.counts
        if self._reset and self._reset[0] <= index < self._reset[0] + CLOCK_RESET_ORDERS:
            counts["stamped by a reset clock"] += lines
            return self.base(CLOCK_RESET_DATE, second - self._reset[1])
        order_date, order_time = self.base(day, second)
        if day in self.stray_date_days:
            counts["with the date in another format"] += lines
            order_date = self.stray(day, second)[0]
        if self.rng.random() < P_BLANK_TIME:
            counts["with a blank order_time"] += lines
            order_time = ""
        elif day in self.stray_time_days and self.rng.random() < STRAY_TIME_SHARE:
            counts["with the time in another format"] += lines
            order_time = self.stray(day, second)[1]
        return order_date, order_time

    def item_ref(self, item):
        if self.rng.random() < P_BLANK_ITEM:
            self.counts["with a blank item_id"] += 1
            return ""
        if item.retire:
            self.counts["selling an item missing from menu_items"] += 1
        return item.id

    def resend(self, rows):
        """Repeat a block of the day's lines straight after itself, as a sync retry does."""
        if len(rows) > RESEND_BLOCK[0] and self.rng.random() < P_RESEND_DAY:
            size = self.rng.randint(RESEND_BLOCK[0], min(RESEND_BLOCK[1], len(rows)))
            at = self.rng.randrange(len(rows) - size + 1)
            self.counts["sent twice (exact duplicate rows)"] += size
            return rows[:at + size] + rows[at:at + size] + rows[at + size:]
        return rows


def menu_rows(messy):
    rows = [[i.id, i.name, i.category, f"{i.price:.2f}"] for i in MENU if not (messy and i.retire)]
    if messy:
        column = {"item_name": 1, "category": 2, "price": 3}
        for row in rows:
            for name, value in MENU_SLIPS.get(row[0], {}).items():
                row[column[name]] = value
        item_id, name = MENU_LISTED_TWICE
        original = next(i for i in MENU if i.id == item_id)
        rows.append([item_id, name, original.category, f"{original.price:.2f}"])
    return rows


def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, default=Path("data"), help="output folder (default: data)")
    parser.add_argument("--start", type=date.fromisoformat, default=date(2024, 1, 1), help="first day, YYYY-MM-DD")
    parser.add_argument("--end", type=date.fromisoformat, default=date(2025, 12, 31), help="last day, YYYY-MM-DD")
    parser.add_argument("--orders-per-day", type=float, default=110.0,
                        help="baseline average orders per day at the start date (default: 110)")
    parser.add_argument("--seed", type=int, default=42, help="random seed (default: 42)")
    parser.add_argument("--us-datetime", action="store_true",
                        help="write dates as M/D/YY and times as h:MM:SS AM/PM instead of ISO 8601")
    parser.add_argument("--clean", action="store_true",
                        help="leave out the deliberate data-quality problems")
    args = parser.parse_args()
    if args.end < args.start:
        parser.error("--end is before --start")

    args.out.mkdir(parents=True, exist_ok=True)
    fmt = format_us if args.us_datetime else format_iso
    date_format, time_format = (("M/D/YY", "h:MM:SS AM/PM") if args.us_datetime
                                else ("YYYY-MM-DD", "HH:MM:SS, 24-hour"))

    mess = None if args.clean else Mess(args.seed, args.start, args.end, args.us_datetime)

    write_csv(args.out / "menu_items.csv", ["menu_item_id", "item_name", "category", "price"],
              menu_rows(messy=mess is not None))
    write_csv(args.out / "data_dictionary.csv", ["table", "column", "type", "description"],
              ((t, c, kind, text.format(date_format=date_format, time_format=time_format))
               for t, c, kind, text in DATA_DICTIONARY))

    restaurant = Restaurant(args.seed)
    order_id = line_id = 0
    with open(args.out / "order_details.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["order_details_id", "order_id", "order_date", "order_time", "item_id"])
        day = args.start
        while day <= args.end:
            month_idx = (day.year - args.start.year) * 12 + day.month - args.start.month
            count = restaurant.order_count(day, args.orders_per_day, (day - args.start).days)
            orders = list(restaurant.day(day, month_idx, count))
            if mess:
                mess.begin_day(day, [second for second, _ in orders])
            rows = []
            for index, (second, items) in enumerate(orders):
                order_id += 1
                order_date, order_time = (mess.stamp(day, index, second, len(items)) if mess
                                          else fmt(day, second))
                for item in items:
                    line_id += 1
                    rows.append((line_id, order_id, order_date, order_time,
                                 mess.item_ref(item) if mess else item.id))
            writer.writerows(mess.resend(rows) if mess else rows)
            day += timedelta(days=1)

    print(f"{args.start} to {args.end}: {order_id:,} orders, {line_id:,} order lines, "
          f"{len(MENU)} menu items -> {args.out.resolve()}")
    if mess:
        print("Data-quality problems written (--clean leaves them out):")
        for problem, lines in mess.counts.items():
            print(f"  {lines:>6,} order lines {problem}")
        slips = [column for edits in MENU_SLIPS.values() for column in edits]
        print(f"  menu_items.csv: {slips.count('item_name')} names with stray spaces, "
              f"{slips.count('category')} inconsistent category spellings, "
              f"{slips.count('price')} prices with a currency sign, 1 item listed twice, "
              f"{sum(1 for i in MENU if i.retire)} sold item missing")


if __name__ == "__main__":
    main()
