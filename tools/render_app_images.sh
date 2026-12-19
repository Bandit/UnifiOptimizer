#!/bin/sh
# Render the Home Assistant app's card icon and Info-tab logo.
#
#   addon/icon.png  256x256, from docs/img/logo-source.png (1024x1024, the mark
#                   centred on navy): the mark on its navy tile with rounded
#                   corners.
#   addon/logo.png  500 px wide, from docs/img/logo-mono-full.svg (the mark and
#                   the wordmark), on a transparent background so it reads on
#                   Home Assistant's light and dark themes alike.
#
# Runs ImageMagick and rsvg-convert in a throwaway container, so nothing needs
# installing:
#
#   tools/render_app_images.sh
#
# The icon's crop box assumes the mark spans about x 303-721, y 275-749 of the
# source (measured with `magick src.png -channel B -separate -threshold 45%
# -format %@ info:`). Re-measure it if the source artwork changes.
set -eu

repo="$(cd "$(dirname "$0")/.." && pwd)"

# Root inside the container (apk needs it); the outputs are handed back to the
# caller's user at the end.
docker run --rm -e OWNER="$(id -u):$(id -g)" -v "${repo}:/repo" -w /repo alpine:3.20 sh -euc '
apk add -q imagemagick rsvg-convert >/dev/null
src=docs/img/logo-source.png
tmp="$(mktemp -d)"

# Icon: a square around the centred mark, rounded like an app tile.
magick "$src" -crop 680x680+172+172 +repage -resize 256x256 \
  \( -size 256x256 xc:none -fill white -draw "roundrectangle 0,0,255,255,48,48" \) \
  -alpha set -compose DstIn -composite -strip addon/icon.png

# Logo: the designed SVG, rasterised at its own aspect ratio.
rsvg-convert -w 500 docs/img/logo-mono-full.svg -o "$tmp/logo.png"
magick "$tmp/logo.png" -depth 8 -strip addon/logo.png

rm -rf "$tmp"
chown "$OWNER" addon/icon.png addon/logo.png
'
echo "rendered addon/icon.png and addon/logo.png"
