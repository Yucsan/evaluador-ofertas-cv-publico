import type { Progreso } from "../tipos";

interface Props {
  progreso: Progreso;
  /** Nombre accesible de la barra, por ejemplo «Generación» o «Exportación». */
  etiqueta: string;
  /** Qué se está procesando (oferta o documento); va delante del paso en el texto. */
  quien?: string;
  /** Añade «puede tardar unos minutos» (pasos con el modelo en marcha, RF-82). */
  puedeTardar?: boolean;
}

/** Tiempo transcurrido en lenguaje claro: «45 s» o «2 min 5 s». */
export function formatearSegundos(segundos: number): string {
  const total = Math.max(0, Math.floor(segundos));
  return total < 60 ? `${total} s` : `${Math.floor(total / 60)} min ${total % 60} s`;
}

/**
 * Barra de progreso accesible (RF-82, RF-71): `role="progressbar"` con su valor y el texto del paso visible,
 * que también lee el lector de pantalla. Sin animaciones ni temporizadores propios: el tiempo sale de `segundos`.
 */
export default function BarraProgreso({ progreso, etiqueta, quien, puedeTardar = false }: Props) {
  const porcentaje = Math.min(100, Math.max(0, Math.round(progreso.porcentaje)));
  const texto = [
    quien ? `${quien}: ${progreso.paso}` : progreso.paso,
    puedeTardar ? "puede tardar unos minutos" : null,
    `${formatearSegundos(progreso.segundos)} transcurridos`,
  ]
    .filter(Boolean)
    .join(" · ");
  return (
    <div className="progreso">
      <div
        className="progreso-barra"
        role="progressbar"
        aria-label={etiqueta}
        aria-valuenow={porcentaje}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuetext={`${porcentaje} %. ${progreso.paso}`}
      >
        <div className="progreso-relleno" style={{ width: `${porcentaje}%` }} />
      </div>
      <p className="progreso-texto" role="status" aria-live="polite" data-testid="texto-progreso">
        <strong>{porcentaje} %</strong> · {texto}
      </p>
    </div>
  );
}
