package dev.agentvisibility.analysis.application;

import java.time.Instant;
import java.util.List;
import java.util.UUID;

/** Typed mirror of the internal analytical read contract; snake_case preserves all analytical fields. */
public final class AnalysisReadModels {
  private AnalysisReadModels() {}

  public record AnalysisComponentProvenanceResponse(
      UUID analysis_id,
      String analysis_type,
      String document_sha256,
      String analyzer,
      String analyzer_version,
      String judge,
      String judge_version,
      String provider,
      String requested_model,
      String reported_model,
      String prompt_version) {}

  public record AnalysisComponentReference(
      UUID analysis_id,
      String analysis_type,
      String document_sha256) {}

  public record CaptureRunMetadataResponse(
      String outcome,
      Integer http_status,
      Instant started_at,
      Instant finished_at,
      Integer elapsed_ms,
      String record_sha256,
      Instant created_at) {}

  public record CitationSourceObservation(
      Integer source_index,
      String url,
      String title) {}

  public record CitationSupportAttribution(
      Integer support_index,
      List<Integer> source_indices,
      String localization_status,
      Integer start,
      Integer end,
      String text,
      List<UUID> entity_ids) {}

  public record CompetitiveWinRate(
      Integer wins,
      Integer losses,
      Integer comparisons,
      Double value) {}

  public record ConsolidatedEntityObservation(
      UUID entity_id,
      EntityMention mention,
      EntityRecommendation recommendation,
      EntityPerception perception,
      EntityRanking ranking,
      List<Integer> citation_support_indices) {}

  public record EntityCitationSupportObservation(
      UUID run_id,
      AnalysisComponentReference consolidated_analysis,
      AnalysisComponentReference source_analysis,
      Integer support_index,
      List<Integer> source_indices,
      List<CitationSourceObservation> sources,
      String localization_status,
      Integer start,
      Integer end,
      String text) {}

  public record EntityDetailResponse(
      UUID snapshot_id,
      EntityMetricSummary entity,
      List<EntityRunOccurrence> run_occurrences,
      List<EntityRecommendationExample> recommendation_examples,
      List<EntityPerceptionObservation> perception_observations,
      List<EntityRankingObservation> ranking_observations,
      List<EntityRankingRelationObservation> ranking_relations,
      List<EntityCitationSupportObservation> citation_support_observations) {}

  public record EntityListResponse(
      UUID snapshot_id,
      List<EntityMetricSummary> items) {}

  public record EntityMention(
      UUID entity_id,
      String canonical_name,
      Boolean mentioned,
      List<MentionSpan> mentions) {}

  public record EntityMetricSummary(
      UUID entity_id,
      Integer eligible_probe_count,
      MetricValue mention_share,
      MetricValue recommendation_share,
      MetricValue top_1_share,
      MetricValue top_3_share,
      MetricValue citation_share,
      CompetitiveWinRate competitive_win_rate,
      String canonical_name) {}

  public record EntityPerception(
      UUID entity_id,
      List<PerceptionEvidence> perceptions) {}

  public record EntityPerceptionObservation(
      UUID run_id,
      AnalysisComponentReference consolidated_analysis,
      AnalysisComponentReference source_analysis,
      String polarity,
      Integer start,
      Integer end,
      String text) {}

  public record EntityRanking(
      UUID entity_id,
      Integer position,
      Boolean explicitly_ranked,
      List<RankingEvidence> evidence) {}

  public record EntityRankingObservation(
      UUID run_id,
      AnalysisComponentReference consolidated_analysis,
      AnalysisComponentReference source_analysis,
      Integer position,
      List<RankingEvidence> evidence) {}

  public record EntityRankingRelationObservation(
      UUID run_id,
      AnalysisComponentReference consolidated_analysis,
      AnalysisComponentReference source_analysis,
      UUID ahead_entity_id,
      UUID behind_entity_id,
      List<RankingEvidence> evidence) {}

  public record EntityRecommendation(
      UUID entity_id,
      String decision,
      String strength,
      Boolean explicitly_recommended,
      Boolean explicitly_discouraged,
      List<RecommendationEvidence> evidence) {}

  public record EntityRecommendationExample(
      UUID run_id,
      AnalysisComponentReference consolidated_analysis,
      AnalysisComponentReference source_analysis,
      String decision,
      String strength,
      RecommendationEvidence evidence) {}

  public record EntityRunOccurrence(
      UUID run_id,
      AnalysisComponentReference consolidated_analysis,
      AnalysisComponentReference source_analysis,
      UUID normalization_id,
      String normalization_status,
      Boolean mentioned,
      String recommendation_decision,
      Integer ranking_position,
      Integer citation_support_count) {}

  public record EntityVisibilityMetrics(
      UUID entity_id,
      Integer eligible_probe_count,
      MetricValue mention_share,
      MetricValue recommendation_share,
      MetricValue top_1_share,
      MetricValue top_3_share,
      MetricValue citation_share,
      CompetitiveWinRate competitive_win_rate) {}

  public record EvidenceHistoryResponse(
      UUID snapshot_id,
      List<EvidenceItemResponse> items,
      String next_cursor) {}

  public record EvidenceItemResponse(
      UUID run_id,
      UUID entity_id,
      List<UUID> entity_ids,
      String evidence_type,
      Integer start,
      Integer end,
      String text,
      String language,
      String provider,
      String surface,
      String requested_model,
      String reported_model,
      AnalysisComponentReference consolidated_analysis,
      AnalysisComponentProvenanceResponse source_provenance,
      String recommendation_decision,
      String recommendation_strength,
      String polarity,
      Integer position,
      UUID ahead_entity_id,
      UUID behind_entity_id,
      Integer support_index,
      List<Integer> source_indices,
      List<CitationSourceObservation> sources,
      String localization_status) {}

  public record MentionSpan(
      Integer start,
      Integer end,
      String text) {}

  public record MetricCoverage(
      Integer selected_probe_count,
      Integer eligible_probe_count,
      Integer excluded_probe_count,
      MetricExclusions exclusions) {}

  public record MetricExclusions(
      Integer no_response,
      Integer parse_error,
      Integer unsupported,
      Integer text_unavailable) {}

  public record MetricSnapshotDetailResponse(
      UUID id,
      Instant created_at,
      String metric_set,
      String schema_version,
      String calculator,
      String calculator_version,
      String scope_sha256,
      String document_sha256,
      MetricCoverage coverage,
      List<AnalysisComponentReference> consolidated_analyses,
      List<EntityVisibilityMetrics> entities) {}

  public record MetricValue(
      Integer numerator,
      Integer denominator,
      Double value) {}

  public record NormalizationProvenance(
      UUID response_artifact_id,
      String response_sha256,
      String normalizer,
      String normalizer_version) {}

  public record NormalizationReadResponse(
      UUID id,
      String schema_version,
      NormalizedResponse response,
      NormalizedSearch search,
      List<NormalizedCitation> citations,
      List<NormalizedCitationSupport> citation_supports,
      NormalizationProvenance provenance,
      String document_sha256) {}

  public record NormalizedCitation(
      Integer source_index,
      String url,
      String title) {}

  public record NormalizedCitationSupport(
      Integer start_index,
      Integer end_index,
      String text,
      List<Integer> source_indices) {}

  public record NormalizedResponse(
      String text) {}

  public record NormalizedSearch(
      Boolean observed,
      List<String> queries) {}

  public record PerceptionEvidence(
      Integer start,
      Integer end,
      String text,
      String polarity) {}

  public record RankingEvidence(
      Integer start,
      Integer end,
      String text) {}

  public record RankingRelation(
      UUID ahead_entity_id,
      UUID behind_entity_id,
      List<RankingEvidence> evidence) {}

  public record RecommendationEvidence(
      Integer start,
      Integer end,
      String text) {}

  public record RunComponentProvenanceResponse(
      AnalysisComponentProvenanceResponse consolidated,
      AnalysisComponentProvenanceResponse entity_mention,
      AnalysisComponentProvenanceResponse recommendation,
      AnalysisComponentProvenanceResponse perception,
      AnalysisComponentProvenanceResponse ranking,
      AnalysisComponentProvenanceResponse citation_attribution) {}

  public record SnapshotRunDetailResponse(
      UUID snapshot_id,
      UUID run_id,
      UUID consolidated_analysis_id,
      UUID normalization_id,
      String normalization_status,
      String language,
      Boolean text_available,
      String provider,
      String surface,
      String requested_model,
      String reported_model,
      String query,
      CaptureRunMetadataResponse capture,
      NormalizationReadResponse normalization,
      List<ConsolidatedEntityObservation> entities,
      List<EntityMention> mentions,
      List<EntityRecommendation> recommendations,
      List<EntityPerception> perceptions,
      List<EntityRanking> rankings,
      List<RankingRelation> ranking_relations,
      List<CitationSourceObservation> citations,
      List<CitationSupportAttribution> citation_supports,
      RunComponentProvenanceResponse component_provenance) {}

  public record SnapshotRunHistoryResponse(
      List<SnapshotRunListItem> items,
      String next_cursor) {}

  public record SnapshotRunListItem(
      UUID run_id,
      UUID consolidated_analysis_id,
      UUID normalization_id,
      Instant created_at,
      String normalization_status,
      String provider,
      String surface,
      String requested_model,
      String reported_model,
      String query,
      Integer entity_count,
      Integer mention_count,
      Integer recommended_count,
      Integer ranking_observation_count,
      Integer citation_support_count) {}
  public record SourceObservation(UUID run_id, UUID consolidated_analysis_id, Integer source_index,
      String url, List<UUID> owned_entity_ids, Boolean ownership_available) {}
  public record DomainObservation(String hostname, Integer observation_count, List<UUID> run_ids,
      List<String> citation_urls, List<UUID> configured_entity_owners, Integer owned_domain_observation_count,
      List<SourceObservation> observations) {}
  public record SourcesResponse(UUID snapshot_id, String observation_definition, List<DomainObservation> domains,
      Integer unparseable_url_count) {}
}
