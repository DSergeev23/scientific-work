#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
source_dir="${1:?Usage: bash scripts/install-demo.sh /path/to/pancrea_demo_web_4cases}"
target_dir="${CT_DEMO_DIR:-data/demo}"
for case_id in PanTS_00000001 PanTS_00000003 PanTS_00000018 PanTS_00000224; do
  for file in case.json ct.nii.gz predictions/pancreas.nii.gz predictions/pancreatic_lesion.nii.gz predictions_raw/pancreatic_lesion.nii.gz; do
    test -f "$source_dir/cases/$case_id/$file" || { printf 'Missing demo file: %s\n' "$source_dir/cases/$case_id/$file" >&2; exit 1; }
  done
done
mkdir -p "$target_dir/cases"
for case_id in PanTS_00000001 PanTS_00000003 PanTS_00000018 PanTS_00000224; do
  mkdir -p "$target_dir/cases/$case_id/predictions" "$target_dir/cases/$case_id/predictions_raw"
  for file in case.json ct.nii.gz predictions/pancreas.nii.gz predictions/pancreatic_lesion.nii.gz predictions_raw/pancreatic_lesion.nii.gz; do
    cp "$source_dir/cases/$case_id/$file" "$target_dir/cases/$case_id/$file"
  done
done
printf 'Demo cases installed in %s. Restart the server to refresh cached data.\n' "$target_dir"
