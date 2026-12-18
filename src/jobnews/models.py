"""All Pydantic schemas; the only internal import is ``jobnews.doc_language`` (which has no internal imports)."""

from typing import List

from pydantic import BaseModel, Field, field_validator

from jobnews.doc_language import normalize_language


class ExtractedJobPosting(BaseModel):
    company: str = Field(description="Nombre de la empresa que ofrece el puesto.")
    role_title: str = Field(description="Título exacto del puesto.")
    url: str = Field(description="URL directa a la oferta si aparece en el correo; cadena vacía si no existe.")
    summary_description: str = Field(description="Descripción, ubicación, modalidad y requisitos extraídos del correo.")


class ParsedEmailAlertBatch(BaseModel):
    jobs: List[ExtractedJobPosting] = Field(description="Lista de ofertas individuales detectadas dentro del correo de alerta.")


class ScoutEvaluation(BaseModel):
    score: int = Field(description="Puntaje de afinidad de 0 a 100.")
    detected_language: str = Field(description="Código ISO del idioma del aviso: es, en, pt u otro.")
    location_modality_details: str = Field(
        description=(
            "Detalle estricto y literal de ubicación y modalidad (Remoto, Híbrido, Presencial, ciudad/país) "
            "y si la oferta aclara o no frecuencia de asistencia presencial. NO inventes 'Flexible' si no lo dice explícitamente."
        )
    )
    job_key_extract: str = Field(
        description=(
            "Extracto concreto de lo más relevante de la oferta que justifica el puntaje: "
            "Industria/Producto | Responsabilidades y alcance del equipo | Stack o requisitos clave."
        )
    )
    match_reasons: List[str] = Field(description="Exactamente 3 razones concretas por las que encaja con cv_master.")
    red_flags: List[str] = Field(description="Riesgos detectados o requisitos en explicit_non_skills.")
    decision: str = Field(description="'found' si score >= umbral y es válido; 'ignored' en caso contrario.")


class BatchJobEvaluationItem(BaseModel):
    job_index: int = Field(description="Índice numérico exacto de la vacante en la lista enviada.")
    evaluation: ScoutEvaluation


class BatchScoutEvaluationResponse(BaseModel):
    results: List[BatchJobEvaluationItem]


class GapItem(BaseModel):
    requirement: str = Field(description="Requisito pedido por la vacante que falta o es débil en cv_master.")
    honest_framing: str = Field(description="Cómo abordarlo honestamente en entrevista apoyándose en experiencia real.")


class FitAnalysis(BaseModel):
    strengths: List[str] = Field(description="Fortalezas principales alineadas al puesto.")
    gaps: List[GapItem] = Field(description="Brechas honestas detectadas.")


class TailoredExperienceItem(BaseModel):
    company: str
    role_title: str
    period: str
    location: str
    bullets: List[str] = Field(description="Logros seleccionados 100% fieles a cv_master.json, sin resumir ni expandir sin permiso.")


class LanguageEntry(BaseModel):
    language: str
    level: str


class TailorOutput(BaseModel):
    # Declared first on purpose: structured output is generated in field order, so the
    # model commits to the language before writing any of the text below.
    document_language: str = Field(
        default="es", description="es, en o pt: idioma del aviso. Todo el texto siguiente debe estar en este idioma."
    )
    brand_color_hex: str = Field(
        description=(
            "Color hexadecimal (#RRGGBB) principal exacto del logo de la empresa en la publicación "
            "(ej. '#FF0044' para PedidosYa, '#00A859', etc.). Si no se conoce con certeza, devolver '#0050C3'."
        )
    )
    tailored_headline: str = Field(description="Titular profesional adaptado al rol.")
    tailored_summary: str = Field(description="Resumen ejecutivo de 3 a 4 líneas basado estrictamente en hechos reales.")
    selected_metric_ids: List[str] = Field(description="Lista de 4 IDs de core_metrics (ej. ['M01', 'M02', 'M03', 'M04']).")
    adapted_metrics: List[str] = Field(description="Texto de las 4 métricas seleccionadas fiel a cv_master.json.")
    selected_experience: List[TailoredExperienceItem] = Field(description="Experiencias ordenadas respetando máximo 2 páginas.")
    selected_skills: List[str] = Field(description="Habilidades clave tomadas únicamente de skills_inventory.hard_skills.")
    cover_letter: str = Field(description="Carta de presentación concisa (máx. 220 palabras) en el idioma del aviso.")
    fit_analysis: FitAnalysis
    tailored_education: List[str] = Field(default_factory=list)
    tailored_languages: List[LanguageEntry] = Field(default_factory=list)

    @field_validator("document_language", mode="before")
    @classmethod
    def _normalize_document_language(cls, value: object) -> str:
        return normalize_language(value)


class InboxClassification(BaseModel):
    category: str = Field(
        description="Clasificación estricta: 'acknowledgment', 'rejection', 'interview', 'offer', 'sensitive_request' u 'other'."
    )
    needs_human: bool = Field(
        description="True si pide DNI, pasaporte, CBU/datos bancarios, referencias no autorizadas o tiene enlaces sospechosos."
    )
    security_reason: str = Field(
        description="Motivo de alerta si needs_human es True; cadena vacía si no hay riesgo."
    )
    summary: str = Field(description="Resumen ejecutivo en 1-2 líneas del mensaje recibido.")
    suggested_reply_body: str = Field(
        description="Borrador cordial de respuesta (sin asunto ni firma duplicada) si category es 'interview'; vacío en otro caso."
    )


class DifficultQuestion(BaseModel):
    question: str = Field(description="Pregunta difícil probable del entrevistador.")
    key_talking_points: List[str] = Field(description="Puntos clave basados en logros reales de cv_master.json.")


class PrepDossierOutput(BaseModel):
    company_and_role_context: str = Field(description="Análisis del problema de negocio/ingeniería que busca resolver este rol.")
    metrics_alignment: List[str] = Field(description="Mapeo de las 4 métricas enviadas en el CV vs. los dolores del puesto.")
    gap_defense_scripts: List[GapItem] = Field(description="Guion honesto y sólido para defender cada brecha detectada.")
    difficult_questions: List[DifficultQuestion] = Field(description="Exactamente 5 preguntas difíciles esperables con su estrategia de respuesta.")
    strategic_questions_to_ask: List[str] = Field(description="Exactamente 4 preguntas estratégicas para hacerle al entrevistador.")


class FormFieldAction(BaseModel):
    selector: str = Field(description="Selector CSS del campo en el formulario.")
    label: str = Field(description="Etiqueta legible del campo.")
    value: str = Field(description="Valor exacto tomado de cv_master.json o TailorOutput.")


class ApplyFormPlan(BaseModel):
    needs_human: bool = Field(
        description="True si hay campo obligatorio sin respuesta verificable en cv_master.json o pide DNI/pasaporte/CBU."
    )
    blocker_reason: str = Field(description="Motivo detallado del bloqueo si needs_human es True; vacío si no hay bloqueo.")
    fields_to_fill: List[FormFieldAction] = Field(description="Lista de campos seguros para autocompletar.")
    submit_button_text: str = Field(description="Texto del botón final detectado (SOLO para identificarlo y NO presionarlo).")


class ConfigurationError(ValueError):
    def __init__(self, errors: List[str]) -> None:
        self.errors = errors
        super().__init__("Configuration errors:\n" + "\n".join(f"  - {e}" for e in errors))


class StateTransitionError(ValueError):
    def __init__(self, app_id: int, from_state: str, to_state: str) -> None:
        super().__init__(f"app_id={app_id}: transition {from_state!r} → {to_state!r} is not permitted")
