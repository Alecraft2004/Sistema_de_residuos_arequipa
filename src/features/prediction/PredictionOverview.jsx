
import { useState } from 'react'
import { IconBrain, IconCalendar, IconChartBar, IconClock, IconMapPin, IconRefresh, IconSparkles, IconTrash } from '@tabler/icons-react'
import { api } from '../../services/api.js'
import { PageTitle } from '../../shared/ui.jsx'
import './prediction-detail.css'

const today = new Date().toISOString().slice(0, 10)
const currentTime = new Date().toTimeString().slice(0, 5)

const formatNumber = (value) =>
  value == null
    ? '—'
    : new Intl.NumberFormat('es-PE').format(value)

export default function PredictionOverview({ zones = [], token, onRefresh }) {
  const [form, setForm] = useState({
    zona_id: '',
    fecha: today,
    hora: currentTime,
    acumulacion_previa_kg: '500',
    dias_sin_recoleccion: '2',
  })

  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const update = (field) => (event) => {
    setForm((current) => ({ ...current, [field]: event.target.value }))
  }

  const submit = async (event) => {
    event.preventDefault()
    setLoading(true)
    setError('')
    setResult(null)

    try {
      const response = await api('/predicciones', {
        token,
        method: 'POST',
        body: {
          ...form,
          zona_id: Number(form.zona_id),
          acumulacion_previa_kg: Number(form.acumulacion_previa_kg),
          dias_sin_recoleccion: Number(form.dias_sin_recoleccion),
          hora: `${form.hora}:00`,
        },
      })

      setResult(response)
      onRefresh?.()
    } catch (err) {
      setError(err.message || 'No se pudo generar la predicción.')
    } finally {
      setLoading(false)
    }
  }

  const selectedZone = zones.find(
    (zone) => String(zone.id) === String(form.zona_id)
  )

  return (
    <>
      <PageTitle
        eyebrow="Inteligencia predictiva"
        title="Predicción de residuos"
        text="Analiza la generación estimada de residuos y anticipa las necesidades de recolección."
        action={
          <button className="refresh" type="button" onClick={onRefresh}>
            <IconRefresh size={17} />
            Actualizar
          </button>
        }
      />

      <div className="prediction-layout prediction-screen">
        <form className="prediction-form glass" onSubmit={submit}>
          <div className="prediction-section-heading">
            <span className="prediction-icon"><IconMapPin size={19} /></span>
            <div>
              <h2>Parámetros de análisis</h2>
              <p>Configura las condiciones de la zona.</p>
            </div>
          </div>

          <label className="prediction-field">
            <span>Zona de análisis</span>
            <select
              value={form.zona_id}
              onChange={update('zona_id')}
              required
            >
              <option value="">Seleccionar zona</option>
              {zones.map((zone) => (
                <option key={zone.id} value={zone.id}>
                  {zone.distrito} - {zone.nombre}
                </option>
              ))}
            </select>
          </label>

          <label className="prediction-field">
            <span>Acumulación observada (kg)</span>
            <div className="prediction-input-wrap">
              <IconTrash size={17} />
              <input
                type="number"
                min="0"
                value={form.acumulacion_previa_kg}
                onChange={update('acumulacion_previa_kg')}
                required
              />
              <small>kg</small>
            </div>
          </label>

          <label className="prediction-field">
            <span>Días sin recolección</span>
            <div className="prediction-input-wrap">
              <IconCalendar size={17} />
              <input
                type="number"
                min="0"
                max="30"
                value={form.dias_sin_recoleccion}
                onChange={update('dias_sin_recoleccion')}
                required
              />
              <small>días</small>
            </div>
          </label>

          <div className="prediction-datetime">
            <label className="prediction-field">
              <span>Fecha de evaluación</span>
              <input
                type="date"
                value={form.fecha}
                onChange={update('fecha')}
                required
              />
            </label>

            <label className="prediction-field">
              <span>Hora</span>
              <input
                type="time"
                value={form.hora}
                onChange={update('hora')}
                required
              />
            </label>
          </div>

          {error && <div className="prediction-error">{error}</div>}

          <button
            className="prediction-submit"
            type="submit"
            disabled={loading || !zones.length}
          >
            <IconSparkles size={19} />
            {loading ? 'Generando análisis...' : 'Generar análisis'}
          </button>

          <p className="prediction-form-note">
            <IconBrain size={15} />
            Análisis generado mediante el modelo predictivo AQPredict.
          </p>
        </form>

        <section className="prediction-analysis glass">
          {!result ? (
            <div className="prediction-welcome">
              <div className="prediction-welcome-icon">
                <IconChartBar size={38} />
              </div>
              <span className="prediction-overline">ANÁLISIS PREDICTIVO</span>
              <h2>Resultados de predicción</h2>
              <p>
                Configura los parámetros de la zona y genera un análisis
                para visualizar la cantidad estimada de residuos,
                el nivel de generación y la prioridad operativa.
              </p>
              <div className="prediction-hint">
                <IconSparkles size={17} />
                Los resultados aparecerán aquí.
              </div>
            </div>
          ) : (
            <div className="prediction-result">
              <div className="prediction-result-heading">
                <div>
                  <span className="prediction-overline">RESULTADO DEL MODELO</span>
                  <h2>Predicción generada</h2>
                  <p>{result.zona} · {result.distrito}</p>
                </div>
                <span className="prediction-success">
                  <IconSparkles size={17} />
                  Completado
                </span>
              </div>

              <div className="prediction-main-result">
                <span>Cantidad estimada de residuos</span>
                <strong>{formatNumber(result.cantidad_estimada_kg)}</strong>
                <small>kilogramos estimados</small>
              </div>

              <div className="prediction-result-grid">
                <div>
                  <span>Nivel de generación</span>
                  <strong>{result.nivel}</strong>
                </div>
                <div>
                  <span>Prioridad operativa</span>
                  <strong>{result.prioridad}</strong>
                </div>
              </div>

              <div className="prediction-recommendation">
                <IconBrain size={21} />
                <div>
                  <b>Recomendación del modelo</b>
                  <p>{result.recomendacion}</p>
                </div>
              </div>

              <button
                className="prediction-again"
                type="button"
                onClick={() => setResult(null)}
              >
                Generar otra predicción
              </button>
            </div>
          )}
        </section>
      </div>
    </>
  )
}
