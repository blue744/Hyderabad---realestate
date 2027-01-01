# Hyderabad---realestate
Realestate 

## Publishing articles

The Articles & News hub is `articles/index.html`. To publish an article, copy an existing
file in `articles/`, give it a unique descriptive `.html` filename, and replace the title,
description, canonical and social URLs, Article schema, date, and article text. Add a card
linking to the new file in `articles/index.html`. Write original content and cite reliable
sources where appropriate; verify factual claims and dates before publishing.

Run `python scripts/generate_sitemap.py`, then commit the article, hub and sitemap changes
to `main`. The news archive at `news/index.html` is separate and is not automatically
updated by the article hub.

## Project directory and sitemap

After adding or updating static project pages, run
`python scripts/generate_project_directory.py` followed by
`python scripts/generate_sitemap.py`, and commit both generated files. The directory
includes indexable, self-canonical project pages under `projects/`; check project
details against authoritative sources before publishing.
