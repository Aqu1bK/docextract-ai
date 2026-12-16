# docextract-ai/apps/api/tests/test_domain_capabilities.py

"""Pure tests for the capability vocabulary (Phase 11.5, extended in 12).

These need no database, client, or fixtures — they pin the two rules
everything else leans on: the union of capabilities across roles, and
the most-permissive-wins document scope. They run anywhere the package
imports, which makes them the first line of defense against a typo'd
capability string silently locking a role out of its own job.

Phase 12 added ``users:manage`` (the gate the users administration
surface checks). Phase 12.6 removed the settings vocabulary together
with the feature — the admin matrix below pins its absence so the
removed capability cannot silently re-enter the table, and the
admin-only test now guards the one administration capability that
remains.
"""

from app.domain.enums import (
    ROLE_CAPABILITIES,
    DocumentStatus,
    RoleName,
    capabilities_for_roles,
    scope_for_capabilities,
)


class TestCapabilitiesForRoles:
    def test_admin_receives_every_capability(self) -> None:
        all_capabilities = {cap for caps in ROLE_CAPABILITIES.values() for cap in caps}
        assert set(capabilities_for_roles([RoleName.ADMIN])) == all_capabilities

    def test_viewer_receives_view_approved_only(self) -> None:
        assert capabilities_for_roles([RoleName.VIEWER]) == ["documents:view_approved"]

    def test_uploader_receives_upload_and_view_own(self) -> None:
        assert capabilities_for_roles([RoleName.UPLOADER]) == [
            "documents:upload",
            "documents:view_own",
        ]

    def test_reviewer_receives_review_surface_not_admin_ops(self) -> None:
        reviewer = set(capabilities_for_roles([RoleName.REVIEWER]))
        assert "documents:view_queue" in reviewer
        assert "extractions:edit" in reviewer
        assert "documents:approve" in reviewer
        assert "audit:read" not in reviewer
        assert "jobs:retry" not in reviewer
        assert "users:manage" not in reviewer

    def test_multi_role_user_gets_the_union(self) -> None:
        union = set(capabilities_for_roles([RoleName.UPLOADER, RoleName.VIEWER]))
        assert union == set(ROLE_CAPABILITIES[RoleName.UPLOADER]) | set(
            ROLE_CAPABILITIES[RoleName.VIEWER]
        )

    def test_unknown_role_grants_nothing(self) -> None:
        assert capabilities_for_roles(["does-not-exist"]) == []

    def test_result_is_sorted_and_deduplicated(self) -> None:
        result = capabilities_for_roles(["viewer", "viewer"])
        assert result == sorted(set(result))


class TestScopeForCapabilities:
    def test_view_all_resolves_to_all(self) -> None:
        assert scope_for_capabilities(["documents:view_all"]) == "all"

    def test_view_own_resolves_to_own(self) -> None:
        assert scope_for_capabilities(["documents:view_own", "documents:upload"]) == "own"

    def test_view_approved_only_resolves_to_approved(self) -> None:
        assert scope_for_capabilities(["documents:view_approved"]) == "approved"

    def test_most_permissive_scope_wins_for_multi_role_users(self) -> None:
        # An admin who also holds the viewer role still reads all documents.
        caps = set(ROLE_CAPABILITIES[RoleName.ADMIN]) | set(ROLE_CAPABILITIES[RoleName.VIEWER])
        assert scope_for_capabilities(caps) == "all"

    def test_no_view_capabilities_resolves_to_the_narrowest_scope(self) -> None:
        # Unreachable through the read endpoints (they gate on roles first);
        # the pure function is total and denies by default.
        assert scope_for_capabilities(["exports:create"]) == "approved"


class TestRoleCapabilitiesTable:
    def test_every_capability_maps_to_the_documented_role_matrix(self) -> None:
        assert ROLE_CAPABILITIES[RoleName.ADMIN] == (
            "documents:view_approved",
            "documents:upload",
            "documents:view_own",
            "documents:view_queue",
            "documents:view_all",
            "extractions:edit",
            "documents:approve",
            "documents:reject",
            "exports:create",
            "audit:read",
            "jobs:retry",
            "users:manage",
        )
        assert ROLE_CAPABILITIES[RoleName.REVIEWER] == (
            "documents:upload",
            "documents:view_own",
            "documents:view_queue",
            "extractions:edit",
            "documents:approve",
            "documents:reject",
            "exports:create",
        )
        assert ROLE_CAPABILITIES[RoleName.UPLOADER] == (
            "documents:upload",
            "documents:view_own",
        )
        assert ROLE_CAPABILITIES[RoleName.VIEWER] == ("documents:view_approved",)

    def test_administration_capability_is_admin_only(self) -> None:
        # The one administration surface (people) must not leak into the
        # working roles; the mirror in apps/web/lib/permissions.ts is
        # pinned to the same fact by its own test.
        for role in (RoleName.REVIEWER, RoleName.UPLOADER, RoleName.VIEWER):
            assert "users:manage" not in ROLE_CAPABILITIES[role]

    def test_removed_settings_vocabulary_stays_out(self) -> None:
        # 12.6: the Settings feature left (ADR-008), and its vocabulary
        # left with it. The pin proves neither the capability nor the
        # enum can quietly return.
        for caps in ROLE_CAPABILITIES.values():
            assert "settings:manage" not in caps

        import app.domain.enums as enums

        assert not hasattr(enums, "ExtractionMode")

    def test_enums_still_hold_their_wire_values(self) -> None:
        # The capability table is keyed by RoleName; if a member's value
        # ever drifted from its database string, lookups by plain string
        # (what load_role_names returns) would silently grant nothing.
        assert RoleName.ADMIN == "admin"
        assert DocumentStatus.APPROVED == "approved"
