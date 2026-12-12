import React from 'react';
import { ClientConfig } from '../../lib/api';

interface Props {
  client: ClientConfig;
  itemPlural: string;
  wsName: string;
  onWsNameChange: (v: string) => void;
  wsCity: string;
  onWsCityChange: (v: string) => void;
  wsMinBudget: number;
  onWsMinBudgetChange: (v: number) => void;
  wsRmName: string;
  onWsRmNameChange: (v: string) => void;
  wsRmPhone: string;
  onWsRmPhoneChange: (v: string) => void;
  wsPriorities: string;
  onWsPrioritiesChange: (value: string) => void;
  wsExtraQuestions: string;
  onWsExtraQuestionsChange: (value: string) => void;
  wsLocalitiesCsv: string;
  onWsLocalitiesCsvChange: (v: string) => void;
  cfgSaving: boolean;
  onSaveWorkspaceSettings: (e: React.FormEvent) => void;
  onAddInventory: () => void;
  onEditInventory: (idx: number) => void;
  onDeleteInventory: (idx: number) => void;
  onAddFaq: () => void;
  onEditFaq: (idx: number) => void;
  onDeleteFaq: (idx: number) => void;
}

export function ClientInventoryPanel({
  client,
  itemPlural,
  wsName,
  onWsNameChange,
  wsCity,
  onWsCityChange,
  wsMinBudget,
  onWsMinBudgetChange,
  wsRmName,
  onWsRmNameChange,
  wsRmPhone,
  onWsRmPhoneChange,
  wsPriorities,
  onWsPrioritiesChange,
  wsExtraQuestions,
  onWsExtraQuestionsChange,
  wsLocalitiesCsv,
  onWsLocalitiesCsvChange,
  cfgSaving,
  onSaveWorkspaceSettings,
  onAddInventory,
  onEditInventory,
  onDeleteInventory,
  onAddFaq,
  onEditFaq,
  onDeleteFaq,
}: Props) {
  return (
    <div className="space-y-4">
      <form
        onSubmit={onSaveWorkspaceSettings}
        className="rounded-xl border border-portal-border bg-white p-5 space-y-3 text-xs"
      >
        <div className="flex items-center justify-between">
          <div>
            <h2 className="font-matter font-semibold text-sm text-tx">
              Workspace Profile &amp; Qualification Rules
            </h2>
            <p className="text-[11px] text-tx-tertiary">
              Changes save directly to PostgreSQL for your voice agent.
            </p>
          </div>
          <button
            type="submit"
            disabled={cfgSaving}
            className="h-8 px-3.5 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white font-medium cursor-pointer disabled:opacity-60"
          >
            {cfgSaving ? 'Saving…' : 'Save Profile'}
          </button>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <div>
            <label htmlFor="client-inventory-panel-wsName" className="block text-tx-secondary mb-1">Business Name</label>
            <input
              type="text"
              required
              id="client-inventory-panel-wsName"
              value={wsName}
              onChange={(e) => onWsNameChange(e.target.value)}
              className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
            />
          </div>
          <div>
            <label htmlFor="client-inventory-panel-wsCity" className="block text-tx-secondary mb-1">Primary City</label>
            <input
              type="text"
              required
              id="client-inventory-panel-wsCity"
              value={wsCity}
              onChange={(e) => onWsCityChange(e.target.value)}
              className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
            />
          </div>
          <div>
            <label htmlFor="client-inventory-panel-wsMinBudget" className="block text-tx-secondary mb-1">Min Budget (INR)</label>
            <input
              type="number"
              min={0}
              id="client-inventory-panel-wsMinBudget"
              value={wsMinBudget}
              onChange={(e) => onWsMinBudgetChange(Number(e.target.value))}
              className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
            />
          </div>
          <div>
            <label htmlFor="client-inventory-panel-wsRmName" className="block text-tx-secondary mb-1">Escalation Contact Name</label>
            <input
              type="text"
              id="client-inventory-panel-wsRmName"
              value={wsRmName}
              onChange={(e) => onWsRmNameChange(e.target.value)}
              className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
            />
          </div>
          <div>
            <label htmlFor="client-inventory-panel-wsRmPhone" className="block text-tx-secondary mb-1">Escalation Phone</label>
            <input
              type="text"
              id="client-inventory-panel-wsRmPhone"
              value={wsRmPhone}
              onChange={(e) => onWsRmPhoneChange(e.target.value)}
              className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
            />
          </div>
          <div>
            <label htmlFor="client-inventory-panel-wsLocalitiesCsv" className="block text-tx-secondary mb-1">Target Localities (comma-separated)</label>
            <input
              type="text"
              id="client-inventory-panel-wsLocalitiesCsv"
              value={wsLocalitiesCsv}
              onChange={(e) => onWsLocalitiesCsvChange(e.target.value)}
              className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
            />
          </div>
          <label className="block text-tx-secondary">
            Discovery priorities (up to 12, comma-separated)
            <input value={wsPriorities} onChange={e => onWsPrioritiesChange(e.target.value)}
              placeholder="location, budget, timeline" maxLength={360}
              className="mt-1 w-full h-8 px-2.5 rounded-lg border border-portal-border-strong" />
          </label>
          <label className="block text-tx-secondary">
            Additional details to ask about (up to 12, comma-separated)
            <input value={wsExtraQuestions} onChange={e => onWsExtraQuestionsChange(e.target.value)}
              placeholder="commute, parking" maxLength={360}
              className="mt-1 w-full h-8 px-2.5 rounded-lg border border-portal-border-strong" />
          </label>
        </div>
      </form>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <div className="lg:col-span-7 rounded-xl border border-portal-border bg-white overflow-hidden">
          <div className="px-4 py-3 border-b border-portal-border bg-portal-surface flex items-center justify-between">
            <h2 className="font-matter font-semibold text-sm text-tx">Active {itemPlural}</h2>
            <button
              type="button"
              onClick={onAddInventory}
              className="h-7 px-2.5 rounded-md bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white text-[11px] font-medium cursor-pointer"
            >
              + Add Item
            </button>
          </div>
          <div className="divide-y divide-portal-subtle">
            {client.inventory.map((item, idx) => (
              <div key={item.project_id} className="p-4 space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-sm text-tx">{item.name}</span>
                  <div className="flex items-center gap-1.5">
                    <span className="font-matter-semi-mono text-[11px] px-2 py-0.5 rounded bg-portal-subtle text-tx-secondary">
                      {item.locality}
                    </span>
                    <button
                      type="button"
                      onClick={() => onEditInventory(idx)}
                      className="px-2 py-0.5 rounded border border-portal-border-strong text-[11px] text-tx cursor-pointer"
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      disabled={cfgSaving}
                      onClick={() => onDeleteInventory(idx)}
                      className="px-2 py-0.5 rounded border border-red-200 text-red-700 hover:bg-red-50 disabled:opacity-60 text-[11px] cursor-pointer"
                    >
                      Delete
                    </button>
                  </div>
                </div>
                <p className="text-xs text-tx-secondary">
                  {item.asset_category.replace(/_/g, ' ')} · {item.area_range_sqft} ·{' '}
                  <strong>{item.price_band_inr}</strong>
                </p>
                <p className="text-[11px] text-tx-tertiary">{item.highlights.join(' · ')}</p>
              </div>
            ))}
            {client.inventory.length === 0 && (
              <p className="p-6 text-xs text-tx-tertiary text-center">
                No catalog items configured yet. Click + Add Item above.
              </p>
            )}
          </div>
        </div>

        <div className="lg:col-span-5 rounded-xl border border-portal-border bg-white overflow-hidden">
          <div className="px-4 py-3 border-b border-portal-border bg-portal-surface flex items-center justify-between">
            <h2 className="font-matter font-semibold text-sm text-tx">Approved FAQ Guardrails</h2>
            <button
              type="button"
              onClick={onAddFaq}
              className="h-7 px-2.5 rounded-md bg-sr-indigo-700 hover:bg-sr-indigo-800 text-white text-[11px] font-medium cursor-pointer"
            >
              + Add FAQ
            </button>
          </div>
          <div className="divide-y divide-portal-subtle">
            {client.faqs.map((faq, idx) => (
              <div key={idx} className="p-4 space-y-1">
                <div className="flex items-start justify-between gap-2">
                  <p className="font-medium text-xs text-tx">{faq.question}</p>
                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      onClick={() => onEditFaq(idx)}
                      className="px-2 py-0.5 rounded border border-portal-border-strong text-[10px] text-tx cursor-pointer"
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      disabled={cfgSaving}
                      onClick={() => onDeleteFaq(idx)}
                      className="px-2 py-0.5 rounded border border-red-200 text-red-700 hover:bg-red-50 disabled:opacity-60 text-[10px] cursor-pointer"
                    >
                      Delete
                    </button>
                  </div>
                </div>
                <p className="text-xs text-tx-secondary leading-relaxed">{faq.answer}</p>
              </div>
            ))}
            {client.faqs.length === 0 && (
              <p className="p-6 text-xs text-tx-tertiary text-center">No FAQ guardrails added yet.</p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
