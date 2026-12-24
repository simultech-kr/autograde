"""Check model bindings against the registry without applying an institution profile."""
from decimal import Decimal
from itertools import product
from pathlib import Path
import re

import pytest

from autograde.management_ses import ConfigurationError, compile_plan, load_json


ROOT = Path(__file__).resolve().parents[2]
RUBRIC = ROOT / 'design/rubrics/observer.rubric.example.json'
CATALOG = ROOT / 'design/ses/product-line.catalog.example.json'
COMPOSITION = ROOT / 'design/ses/platform-composition.example.json'
INSTITUTION = ROOT / 'design/ses/institution-plugins.ses.json'


@pytest.mark.parametrize('path', [RUBRIC, CATALOG, COMPOSITION, INSTITUTION])
def test_design_assets_cannot_activate_current_management_runtime(path):
    data = load_json(path)
    assert data['status'] == 'design_only'
    assert data['runtime_ready'] is False and data['apply_supported'] is False
    with pytest.raises(ConfigurationError):
        compile_plan(load_json(ROOT / 'design/ses/management.ses.json'), data)


def test_rubric_levels_rule_references_and_total():
    rubric = load_json(RUBRIC)
    criteria = rubric['criteria']
    assert len({c['criterion_id'] for c in criteria}) == len(criteria)
    assert sum(Decimal(c['maximum_points']) for c in criteria) == Decimal(rubric['scoring']['maximum_points'])
    for criterion in criteria:
        assert Decimal(criterion['maximum_points']) > 0
        levels = criterion['levels']
        ids = {level['level_id'] for level in levels}
        assert len(ids) == len(levels)
        ratios = [Decimal(level['ratio']) for level in levels]
        assert ratios == sorted(set(ratios)) and ratios[0] == 0 and ratios[-1] == 1
        if criterion['evaluator_kind'] == 'deterministic':
            count = len(criterion['evidence']['case_ids'])
            assert len(set(criterion['evidence']['case_ids'])) == count
            rule = criterion['rule']
            assert rule['all_cases_must_have_valid_results'] is True
            assert set(rule['level_by_count']) == {str(n) for n in range(count + 1)}
            assert set(rule['level_by_count'].values()) <= ids
            assert criterion['infrastructure_failure'] == 'blocked_not_zero'
        else:
            assert criterion['review_reason_required'] is True


@pytest.mark.parametrize('index', [0, 1, 2])
def test_illustrative_rubric_arithmetic_not_an_evaluator(index):
    rubric = load_json(RUBRIC)
    example = rubric['illustrative_checks'][index]
    weights = [Decimal(c['maximum_points']) for c in rubric['criteria']]
    ratios = example['ratios']
    assert len(weights) == len(ratios)
    earned = sum(w * Decimal(r) for w, r in zip(weights, ratios) if r is not None)
    if None in ratios:
        assert example['expected_total'] is None
        assert earned == Decimal(example['partial_earned'])
        assert sum(w for w, r in zip(weights, ratios) if r is not None) == Decimal(example['partial_maximum'])
    else:
        assert earned == Decimal(example['expected_total'])


def test_product_template_feature_closure_and_acyclic_dependencies():
    catalog = load_json(CATALOG)
    features = {f['feature_id']: f for f in catalog['features']}
    assert len(features) == len(catalog['features'])
    visiting, visited = set(), set()

    def walk(key):
        assert key in features and key not in visiting
        if key in visited:
            return
        visiting.add(key)
        for requirement in features[key]['requires']:
            walk(requirement)
        visiting.remove(key)
        visited.add(key)

    for key in features:
        walk(key)
    mandatory = {key for key, value in features.items() if value.get('mandatory')}
    assert mandatory == {'platform.core'}
    assert len({t['template_id'] for t in catalog['templates']}) == len(catalog['templates'])
    for template in catalog['templates']:
        selected = set(template['features'])
        assert len(selected) == len(template['features'])
        assert mandatory <= selected <= set(features)
        for key in selected:
            assert set(features[key]['requires']) <= selected
        assert template['commercial_name_provisional'] is True


def test_institution_ses_choices_match_catalog_and_runtime_registry():
    from autograde.institution_plugins import PLUGIN_IDS, plugin_ids

    model = load_json(INSTITUTION)
    example = load_json(COMPOSITION)['platform']['institution_plugins']
    assert model['scope'] == 'institution'
    assert model['schema_version'] == example['model'] == 'autograde.institution.plugins.ses.v1'
    assert PLUGIN_IDS == {'google_login': 'identity.google_oidc', 'classroom': 'integration.google_classroom'}

    catalog = load_json(CATALOG)['features']
    core = next(feature for feature in catalog if feature['feature_id'] == 'platform.core')
    options = [f for f in catalog if f.get('scope') == 'institution']
    assert sorted(f['selection'] for f in options) == sorted(PLUGIN_IDS)
    for feature in options:
        assert feature['requires'] == ['platform.core']
        assert feature['plugin_ids'] == [PLUGIN_IDS[feature['selection']]]
        assert 'google_web_client' in feature['readiness_gate']
        assert ('classroom_api' in feature['readiness_gate']) == (feature['selection'] == 'classroom')

    labels, mandatory, variants = set(), set(), {}

    def visit(node, parent=None):
        kind, label, children = node['type'], node['label'], node['children']
        assert label not in labels
        labels.add(label)
        assert kind in {'entity', 'aspect', 'specialization'}
        assert (kind == 'entity') != (parent == 'entity')
        fields = {'type', 'label', 'children'}
        if kind == 'specialization':
            fields.add('selection')
            key = node['selection']
            assert key in PLUGIN_IDS and key not in variants
            assert len(children) == 2 and all(type(c['value']) is bool and not c['children'] for c in children)
            variants[key] = {c['value']: c.get('plugin_id') for c in children}
            assert variants[key] == {False: None, True: PLUGIN_IDS[key]}
        elif kind == 'aspect':
            assert children
        elif not children:
            if parent == 'specialization':
                fields.add('value')
                if node['value']:
                    fields.add('plugin_id')
            else:
                fields.add('plugin_id')
                assert node['plugin_id'] not in mandatory
                mandatory.add(node['plugin_id'])
        else:
            assert kind == 'entity' and len(children) == 1
        assert node.keys() == fields
        for child in children:
            visit(child, kind)

    visit(model['root'])
    assert mandatory == {'identity.roster_password', 'enrollment.roster_csv'}
    assert mandatory <= set(core['plugin_ids'])
    assert variants.keys() == PLUGIN_IDS.keys() == example['selections'].keys()
    assert list(plugin_ids(**example['selections'])) == example['selected_plugin_ids']
    for values in product((False, True), repeat=len(variants)):
        selected = dict(zip(variants, values))
        optional = tuple(variants[k][v] for k, v in selected.items() if variants[k][v])
        assert plugin_ids(**selected) == optional


def test_course_design_bindings_include_rubric_prerequisites():
    composition = load_json(COMPOSITION)
    keys = [c['course_key'] for c in composition['course_offerings']]
    assert len(keys) == len(set(keys)) == 2
    for course in composition['course_offerings']:
        plugins = set(course['required_plugins'])
        assert len(plugins) == len(course['required_plugins'])
        assert {'rubric.catalog', 'rubric.binding', 'evaluation.rubric', 'evaluator.deterministic'} <= plugins
        assert 'rubric_and_binding_not_approved' in course['activation_blockers']
        if course['selections']['assessment'] == 'HybridRubric':
            assert 'evaluator.instructor' in plugins
            assert composition['platform']['identity'] == 'PersonalInstructorIdentity'


@pytest.mark.parametrize('name', ['rubric-evaluation-plugin.md', 'software-product-line.md',
                                 'platform-plugin-ses.md', 'learning-achievement-plugin.md',
                                 'institution-product.md', 'portal-information-architecture.md'])
def test_architecture_relative_links_exist(name):
    document = ROOT / 'docs/architecture' / name
    for target in re.findall(r'\]\(([^)]+)\)', document.read_text()):
        if '://' not in target:
            assert (document.parent / target.split('#')[0]).resolve().exists(), target
