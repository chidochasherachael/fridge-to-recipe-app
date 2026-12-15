# Fridge-to-Recipe

An app that turns what someone has in their fridge, plus the pantry staples they keep, into one recipe they can cook and a short list of what to buy for it.

## Inputs

**Fridge list**:
The ingredients the user confirmed on the review screen, each named exactly as in TheMealDB's ingredient catalogue. Built from a photo, a typed list, or both.
_Avoid_: scan result, ingredient list, inventory

**General name**:
A broad catalogue name such as Chicken, Beef or Vegetables that stands for several more specific ones (chicken breasts, chicken thighs...). The user may keep one on the fridge list; it never counts as having a specific ingredient, only as a hint to check.
_Avoid_: generic ingredient, category

**Pantry staples**:
Long-keeping basics (salt, oil, rice...) the user has ticked as always in their kitchen. Kept in the user's settings, separate from the fridge list.
_Avoid_: basics, cupboard items, defaults

**Meal type**:
The kind of meal the user wants: breakfast, main meal or dessert. Optional; when chosen, a hard filter on which recipes can be picked. One recipe can be of more than one meal type (pancakes: breakfast and dessert).
_Avoid_: category (that is TheMealDB's own grouping), course

**Number of people**:
How many the user is cooking for. Taken into account when choosing a recipe; it never changes a recipe's stated quantities.
_Avoid_: servings, portions

**Scenario hint**:
An optional nudge such as the season or an occasion (Christmas, Thanksgiving) that Claude weighs when it judges the shortlist. Never a filter.
_Avoid_: theme, filter

## Matching

**Shortlist**:
The best-scoring candidate recipes that Claude judges between before it picks one.
_Avoid_: results, candidates list

**Have**:
A recipe ingredient covered by the fridge list.

**Assumed staple**:
A recipe ingredient covered by a ticked pantry staple rather than by the fridge list.
_Avoid_: pantry match

**Missing ingredients**:
Recipe ingredients covered by neither the fridge list nor a ticked pantry staple, worked out for the chosen recipe.
_Avoid_: shopping list (that is a different thing), gaps

**Shopping list**:
What the user is shown to buy for the chosen recipe, built from its missing ingredients (and any assumed staples the user says they're out of).
_Avoid_: missing items, grocery list

## Steps

**Agent search**:
The step that takes the fridge list, pantry staples and the user's meal preferences, and picks one recipe with its have / missing / assumed-staple breakdown.
_Avoid_: recipe finder, matcher

**Hand-off**:
What agent search passes to the shopping-list step: the chosen recipe and its breakdown, so missing ingredients are worked out once.
