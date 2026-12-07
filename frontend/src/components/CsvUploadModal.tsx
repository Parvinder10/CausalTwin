import React, { useState } from 'react'
import { Download, FileSpreadsheet, Upload, X } from 'lucide-react'
import { api } from '../api'

interface Props {
  open: boolean
  onClose: () => void
  onUploaded: () => void
  currentScenarioId: string
}

export const CsvUploadModal: React.FC<Props> = ({
  open,
  onClose,
  onUploaded,
  currentScenarioId,
}) => {
  const [file, setFile] = useState<File | null>(null)
  const [targetCol, setTargetCol] = useState('')
  const [ctrlCols, setCtrlCols] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  if (!open) return null

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!file) return
    setLoading(true)
    setError(null)
    try {
      await api.uploadCsv(file, targetCol.trim() || undefined, ctrlCols.trim() || undefined)
      onUploaded()
      onClose()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Upload failed')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="fixed inset-0 z-50 bg-black/70 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="bg-[#0F1623] border border-[#253248] rounded-xl max-w-lg w-full shadow-2xl overflow-hidden">
        <div className="px-4 py-3 border-b border-[#1E293B] flex items-center justify-between bg-[#111927]">
          <div className="flex items-center gap-2">
            <FileSpreadsheet className="w-4 h-4 text-cyan-400" />
            <h3 className="text-sm font-semibold text-slate-100">
              Ingest Heterogeneous Time-Series & Event CSV
            </h3>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded hover:bg-slate-800 text-slate-400 hover:text-slate-200 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-4 space-y-4 text-xs">
          <p className="text-slate-400 leading-relaxed">
            Upload a CSV containing continuous sensor telemetry, discrete event flags/labels, and a
            target failure column. CausalTwin will automatically discover its causal DAG, fit an
            SCM, and compute optimal interventions.
          </p>

          <div className="flex items-center justify-between bg-[#0A0F1A] border border-[#1E293B] rounded-lg px-3 py-2">
            <span className="text-slate-300">Need a formatted sample dataset?</span>
            <a
              href={`/api/twin/sample-csv?scenario_id=${encodeURIComponent(currentScenarioId)}`}
              download
              className="inline-flex items-center gap-1.5 text-cyan-400 hover:text-cyan-300 font-medium"
            >
              <Download className="w-3.5 h-3.5" />
              Download Sample CSV
            </a>
          </div>

          <div>
            <label className="block text-slate-300 font-medium mb-1">CSV File</label>
            <input
              type="file"
              accept=".csv,text/csv"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              className="w-full text-slate-300 bg-[#0A0F1A] border border-[#253248] rounded-lg p-2 file:mr-3 file:py-1 file:px-3 file:rounded file:border-0 file:bg-cyan-500/20 file:text-cyan-300 file:text-xs file:font-semibold"
              required
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-slate-300 font-medium mb-1">
                Target Failure Column (optional)
              </label>
              <input
                type="text"
                value={targetCol}
                onChange={(e) => setTargetCol(e.target.value)}
                placeholder="e.g. failure_prob"
                className="w-full bg-[#0A0F1A] border border-[#253248] rounded-lg px-3 py-2 text-slate-200 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
              />
            </div>
            <div>
              <label className="block text-slate-300 font-medium mb-1">
                Controllable Levers (comma-sep)
              </label>
              <input
                type="text"
                value={ctrlCols}
                onChange={(e) => setCtrlCols(e.target.value)}
                placeholder="e.g. spindle_rpm,coolant_flow"
                className="w-full bg-[#0A0F1A] border border-[#253248] rounded-lg px-3 py-2 text-slate-200 placeholder:text-slate-500 focus:outline-none focus:border-cyan-500"
              />
            </div>
          </div>

          {error && (
            <div className="p-2.5 rounded-lg bg-rose-500/15 border border-rose-500/30 text-rose-200">
              {error}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={!file || loading}
              className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold cursor-pointer disabled:opacity-50"
            >
              <Upload className="w-3.5 h-3.5" />
              {loading ? 'Discovering Causal Graph...' : 'Ingest & Discover'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
