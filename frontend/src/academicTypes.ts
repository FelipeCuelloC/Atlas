export interface AcademicReference {
  paper_id: string; claim_id: string; relation: "supports" | "limits" | "contradicts";
  page: number | null; version_hash: string | null;
}
export interface AcademicMethod {
  method_id: string; module: string; name: string; claim: string;
  assumptions: string[]; limits: string[]; implementation_status: string;
  validation_status: string; references: AcademicReference[];
}
export interface LibraryVersion {
  paper_id: string; sha256: string; source: string; size_bytes: number;
  imported_at: string; rights_basis: string; readability: string;
}
export interface AcademicPaper {
  paper_id: string; title: string; authors: string[]; year: number; identifier: string;
  source_url: string; publication_type: string; editorial_status: string;
  editorial_checked_at: string | null; summary: string; limits: string[];
  evaluation: Record<string, string>; versions: LibraryVersion[];
  pdf_status: string; pdf_reason: string | null; methods: AcademicMethod[];
  pdf_version: string; review_status: string;
  verified_versions?: {sha256: string; version_label: string; source_url: string}[];
}
export interface LibraryResponse {
  papers: AcademicPaper[]; methods: AcademicMethod[]; library_actions_enabled: boolean;
}
export const academicLabels: Record<string, string> = {
  implemented: "Implementado", conceptual_link: "Vínculo conceptual", proposed: "Propuesto",
  policy: "Política", not_replicated: "Sin réplica del paper", not_validated: "Sin validar",
  mathematical_tests_only: "Pruebas matemáticas", engineering_tests_only: "Pruebas de ingeniería",
  prospective_evidence_pending: "Evidencia prospectiva pendiente",
  incomplete_joint_search_history: "Historial conjunto incompleto", unknown: "Sin verificar",
  current: "Estado editorial consultado", corrected: "Corregido", retracted: "Retractado",
  concern: "Expresión de preocupación", peer_reviewed: "Artículo publicado",
  working_paper: "Documento de trabajo", author_manuscript: "Manuscrito de autor",
  author_hosted_copy: "Copia alojada por autor/institución", pending: "Pendiente",
  supports: "Fundamenta", limits: "Limita", contradicts: "Contradice",
  recognition: "Reconocimiento", method: "Método", reproducibility: "Reproducibilidad",
  independent_evidence: "Evidencia independiente", robustness: "Robustez", applicability: "Aplicabilidad",
};
export const academicLabel = (value: string) => academicLabels[value] ?? value;
