# Requirements and tests

Each requirement has at least one test. `tests/integration/test_docs.py` checks that every test named here exists.

Results in this repository have one of four labels:

- **Measured**: observed in a run that you can repeat. See the [validation report](../VALIDATION_REPORT.md).
- **Synthetic**: bundled demo data and prices.
- **Target**: a goal, not a result.
- **Unverified**: built, but not tested in the real environment. See [host compatibility](hosts/compatibility.md).

## Capture

| Requirement | Tests |
|---|---|
| Import has no side effects, no network, no dependencies | `test_import_has_no_side_effects`, `test_core_never_opens_the_network`, `test_core_uses_only_the_standard_library` |
| `@monitor` keeps results, metadata, exceptions and async behavior | `test_minimal_decorator_records_a_run_and_preserves_the_function`, `test_same_exception_and_original_traceback`, `test_async_function_and_cancellation` |
| Generators and other unsupported targets fail clearly | `test_unsupported_targets_fail_at_decoration_time` |
| Tasks, threads and forked processes do not mix | `test_concurrent_tasks_keep_their_own_case`, `test_threads_are_isolated_unless_context_is_copied`, `test_simultaneous_threads_write_valid_lines`, `test_forked_child_writes_its_own_shard` |
| Nested calls become child spans | `test_nested_calls_become_children_without_a_second_root`, `test_nested_run_attaches_to_the_outer_run` |
| RunProof's own failures never reach the application | `test_storage_failure_never_reaches_the_application`, `test_warnings_as_errors_do_not_break_the_application` |
| Disabled mode does nothing | `test_disabled_mode_has_no_effects`, `test_disabled_can_change_at_runtime` |
| Limits truncate visibly | `test_span_limit_truncates_and_marks_the_run`, `test_record_size_limit_drops_spans_but_keeps_a_valid_tree` |

## Storage and privacy

| Requirement | Tests |
|---|---|
| Records match the published schema | `test_records_match_the_published_schema`, `test_round_trip_preserves_zero_and_unknown` |
| Files are private, links are refused | `test_files_are_private_and_ignored_by_git`, `test_symbolic_links_and_special_files_are_refused` |
| Arguments, results, prompts and messages are never stored | `test_canaries_never_leave_process_memory`, `test_only_documented_fields_are_stored` |
| Damaged data is reported without its content | `test_invalid_records_are_rejected_without_echoing_data`, `test_problems_are_reported_by_line_number_only` |

## Diagnostics

| Requirement | Tests |
|---|---|
| Each rule fires at its boundary | `test_repeated_read_counts_only_the_extra_calls`, `test_retry_pressure_boundary_and_recovery`, `test_failure_rate_boundaries`, `test_slow_operation_boundaries`, `test_input_growth_boundaries`, `test_budget_uses_complete_costs_only` |
| Similar but harmless patterns do not fire | `test_repeated_read_false_positives`, `test_the_same_read_in_different_runs_is_not_a_repeat` |
| Costs are exact, unknown is not zero | `test_costs_are_exact_and_cached_tokens_are_not_charged_twice`, `test_zero_cost_model_is_known_and_differs_from_unknown`, `test_unknown_costs_state_a_reason`, `test_partial_and_mixed_currency_totals_are_withheld` |
| Nested model calls count once | `test_nested_model_spans_count_once` |

## Comparison

| Requirement | Tests |
|---|---|
| A cheaper version with new failures fails | `test_cheaper_but_wrong_fails_and_names_the_cases`, `test_negative_control_fails_exactly_two_cases` |
| Missing evidence never passes | `test_insufficient_evidence_never_passes`, `test_missing_evidence_outranks_a_violation_and_still_shows_it` |
| Cases are paired, repetitions averaged first | `test_cheaper_and_correct_passes_even_when_shuffled`, `test_repetitions_are_averaged_within_cases_first` |
| Different datasets, cost bases and models are not hidden | `test_different_dataset_versions_are_incomparable`, `test_incompatible_cost_bases_are_refused`, `test_model_change_is_a_confounder` |
| Intervals need 30 cases and are reproducible | `test_interval_needs_thirty_cases_and_is_reproducible` |
| Documented exit codes | `test_documented_exit_codes` |

## Demo, reports and adapters

| Requirement | Tests |
|---|---|
| The demo's numbers follow from its data | `test_expected_table`, `test_fixture_shape`, `test_oracle_checks_tenant_order_and_status` |
| All formats show the same numbers | `test_all_formats_show_the_same_numbers` |
| HTML is self-contained and treats labels as text | `test_html_is_self_contained_and_accessible`, `test_untrusted_labels_are_inert` |
| OpenAI usage is copied, nothing else | `test_openai_usage_is_copied_and_nothing_else`, `test_openai_installed_types` |
| LangGraph nodes are traced in a real graph | `test_langgraph_real_graph` |
| OpenTelemetry import follows the documented mapping | `test_otlp_import_maps_the_documented_subset` |
| Documentation examples run | `test_readme_examples_run_as_written`, `test_readme_shows_the_real_demo`, `test_examples_run`, `test_playground` |

## Coding assistants

| Requirement | Tests |
|---|---|
| Six tools over stdio, without network access | `test_six_tools_over_stdio_without_network` |
| CLI, library and tools agree | `test_cli_library_and_tool_agree` |
| Access stays inside the approved project | `test_discovery_cannot_leave_the_approved_directory`, `test_symbolic_links_do_not_extend_access`, `test_extra_directories_need_explicit_approval` |
| Labels cannot carry private data or instructions to the assistant | `test_canaries_and_instructions_in_labels_stay_out`, `test_label_rules` |
| Results stay small without losing the decision | `test_large_results_are_cut_without_losing_the_decision` |
| Missing traces lead to a recipe, not to demo data | `test_no_traces_leads_to_a_recipe_not_a_demo` |
| Several baselines lead to a question | `test_several_baselines_ask_instead_of_choosing` |
| Setup previews, applies, checks and removes for every host | `test_full_cycle_for_every_host`, `test_typical_documents_are_restored_exactly`, `test_partial_failure_rolls_back` |
| Existing configuration is never overwritten | `test_conflicts_are_refused`, `test_modified_entries_and_skills_are_kept` |
| Generated bundles match the canonical skill | `test_generated_files_are_current` |

## Local LLM lab

| Requirement | Tests |
|---|---|
| Expected answers come from an independent calculation | `test_oracle_and_grader_do_not_use_runproof`, `test_worlds_are_valid_and_expectations_follow_from_the_oracle` |
| Only a loopback model server is allowed | `test_only_loopback_is_allowed` |
| A model alias is recorded, never silent | `test_model_resolution_is_explicit` |
| Failures stay in the denominators | `test_summary_keeps_failures_in_denominators` |
| At least 30 routing requests, 10 of them negative | `test_case_suite_shape` |
| Deterministic and replay modes need no model | `test_command_line_without_models`, `test_protocol_group` |
