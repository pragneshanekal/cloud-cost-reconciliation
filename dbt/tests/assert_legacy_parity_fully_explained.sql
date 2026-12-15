-- Every team-month difference between the platform and the legacy tool must be
-- explained by a named cause (credits, tag rules, timing, rounding).
-- Fails when: the legacy export changes behaviour (new quirk, or a bucket our team
-- list does not have, e.g. "Shared": it is kept in the grid as unexplained), our allocation or
-- FOCUS totals drift, or one of the named causes is modelled wrongly. The expected
-- legacy number is recomputed from platform data; the export comes from the legacy tool.
select team, month, legacy_cost, expected_legacy_cost, unexplained
from {{ ref('rpt_legacy_parity') }}
where unexplained <> 0
