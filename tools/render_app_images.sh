#!/bin/sh
# Render the Home Assistant app's card icon and Info-tab logo from the source
# artwork, docs/img/logo-source.png (1024x1024, the mark centred on navy).
#
#   addon/icon.png  256x256, the mark on its navy tile with rounded corners.
#   addon/logo.png  500x200, the mark on a transparent background with the
#                   wordmark beside it, in a blue that reads on Home
#                   Assistant's light and dark themes alike.
#
# Runs ImageMagick in a throwaway container, so nothing needs installing:
#
#   tools/render_app_images.sh
#
# The crop boxes assume the mark spans about x 303-721, y 275-749 of the source
# (measured with `magick src.png -channel B -separate -threshold 45% -format %@
# info:`). Re-measure them if the source artwork changes.
set -eu

repo="$(cd "$(dirname "$0")/.." && pwd)"

# Root inside the container (apk needs it); the outputs are handed back to the
# caller's user at the end.
docker run --rm -e OWNER="$(id -u):$(id -g)" -v "${repo}:/repo" -w /repo alpine:3.20 sh -euc '
apk add -q imagemagick font-dejavu >/dev/null
src=docs/img/logo-source.png
tmp="$(mktemp -d)"

# Icon: a square around the centred mark, rounded like an app tile.
magick "$src" -crop 680x680+172+172 +repage -resize 256x256 \
  \( -size 256x256 xc:none -fill white -draw "roundrectangle 0,0,255,255,48,48" \) \
  -alpha set -compose DstIn -composite -strip addon/icon.png

# Logo: lift the mark off its background (alpha from the blue channel: the
# navy stays under ~67, the mark sits near 255), then set the wordmark beside it.
magick "$src" -crop 470x526+277+249 +repage -alpha off \
  \( +clone -channel B -separate +channel -level 32%,78% \) \
  -compose CopyOpacity -composite -trim +repage "$tmp/mark.png"
magick -size 500x200 xc:none \( "$tmp/mark.png" -resize x160 \) -geometry +14+20 -composite \
  -font DejaVu-Sans-Bold -pointsize 38 -fill "#1677ff" -annotate +172+117 UnifiOptimizer \
  -depth 8 -strip addon/logo.png

rm -rf "$tmp"
chown "$OWNER" addon/icon.png addon/logo.png
'
echo "rendered addon/icon.png and addon/logo.png"
