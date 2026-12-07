#!/usr/bin/env python3
"""Offline runtime preset, channel, inventory, and skill validator. No network."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from radar.channels import validate_channels, resolve_channels, bundled_registry, load_publication_qualifications, apply_publication_qualifications, publication_channel, reconcile_plan_manifest_registry  # noqa: E402
from radar.config import validate_bundle  # noqa: E402
from radar.inventory import reconcile  # noqa: E402


def main():
    preset_dir = ROOT / 'presets' / 'ai-engineering'
    bundle = validate_bundle(preset_dir, ROOT)
    if 'channels' in bundle:
        validate_channels(bundle['channels'], bundle)

    coverage = reconcile(ROOT)
    if coverage['unexplained_originals']:
        raise ValueError(f"unexplained original entries: {coverage['unexplained_originals']}")

    skills = sorted((ROOT / 'skills').glob('*/SKILL.md'))
    if len(skills) != 9:
        raise ValueError(f'expected 9 canonical skills, found {len(skills)}')
    for skill in skills:
        text = skill.read_text(encoding='utf-8')
        if not text.startswith('---\n') or f'name: {skill.parent.name}\n' not in text:
            raise ValueError(f'invalid skill frontmatter: {skill}')

    counts = {k: len(bundle[k]['entries']) for k in ('people', 'sources', 'projects', 'discovery')}
    reviewed, blocks, policies = bundled_registry(ROOT)
    plans = resolve_channels(reviewed, reviewed, blocks, record_policies=policies)
    plan_reconciliation = reconcile_plan_manifest_registry(reviewed, plans)
    if any(plan_reconciliation[key] for key in (
            'duplicate_manifest_ids', 'missing_manifest_ids',
            'unregistered_associations', 'unassociated_plan_ids')):
        raise ValueError(f"unreconciled preset plan catalog: {plan_reconciliation}")
    proofs = load_publication_qualifications(ROOT)
    qualified = apply_publication_qualifications(plans, proofs)
    if any(source not in qualified or not qualified[source]['publication_qualified'] for source in proofs):
        raise ValueError('stale publication qualification proof; review exact source plans')
    active = sum(publication_channel('ai-engineering', p) for p in qualified.values())
    print('Runtime validation passed:', json.dumps(counts), f'{len(skills)} skills',
          f"{plan_reconciliation['resolved_count']} manifest/registry-reconciled catalog plans;",
          f"{active} collection-verified publication channels")


if __name__ == '__main__':
    main()
