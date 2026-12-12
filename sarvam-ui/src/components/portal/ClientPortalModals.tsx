import React from 'react';
import {
  BookingConfirmationStatus,
  PropertyListing,
  QualificationStatus,
} from '../../lib/api';
import { Modal } from '../ui/Modal';

interface Props {
  visitNoun: string;
  itemNoun: string;
  inventory: PropertyListing[];
  busy: boolean;
  // Book modal
  bookOpen: boolean;
  onCloseBook: () => void;
  bookProject: string;
  onBookProjectChange: (v: string) => void;
  bookName: string;
  onBookNameChange: (v: string) => void;
  bookPhone: string;
  onBookPhoneChange: (v: string) => void;
  bookTime: string;
  onBookTimeChange: (v: string) => void;
  bookNotes: string;
  onBookNotesChange: (v: string) => void;
  onCreateBooking: (e: React.FormEvent) => void;
  // Edit booking modal
  editBookingOpen: boolean;
  onCloseEditBooking: () => void;
  editBkProject: string;
  onEditBkProjectChange: (v: string) => void;
  editBkTime: string;
  onEditBkTimeChange: (v: string) => void;
  editBkStatus: BookingConfirmationStatus;
  onEditBkStatusChange: (v: BookingConfirmationStatus) => void;
  onSaveBookingEdit: (e: React.FormEvent) => void;
  // Edit lead modal
  editLeadOpen: boolean;
  onCloseEditLead: () => void;
  editLdName: string;
  onEditLdNameChange: (v: string) => void;
  editLdPhone: string;
  onEditLdPhoneChange: (v: string) => void;
  editLdBudgetMin: string;
  onEditLdBudgetMinChange: (v: string) => void;
  editLdBudgetMax: string;
  onEditLdBudgetMaxChange: (v: string) => void;
  editLdLocalities: string;
  onEditLdLocalitiesChange: (v: string) => void;
  editLdTimeline: string;
  onEditLdTimelineChange: (v: string) => void;
  editLdStatus: QualificationStatus;
  onEditLdStatusChange: (v: QualificationStatus) => void;
  editLdNotes: string;
  onEditLdNotesChange: (v: string) => void;
  onSaveLeadEdit: (e: React.FormEvent) => void;
  // Inventory modal
  invModalOpen: boolean;
  onCloseInvModal: () => void;
  invIsEditing: boolean;
  invName: string;
  onInvNameChange: (v: string) => void;
  invCategory: string;
  onInvCategoryChange: (v: string) => void;
  invLocality: string;
  onInvLocalityChange: (v: string) => void;
  invArea: string;
  onInvAreaChange: (v: string) => void;
  invPrice: string;
  onInvPriceChange: (v: string) => void;
  invHighlights: string;
  onInvHighlightsChange: (v: string) => void;
  onSaveInventoryItem: (e: React.FormEvent) => void;
  // FAQ modal
  faqModalOpen: boolean;
  onCloseFaqModal: () => void;
  faqIsEditing: boolean;
  faqQ: string;
  onFaqQChange: (v: string) => void;
  faqA: string;
  onFaqAChange: (v: string) => void;
  onSaveFaqItem: (e: React.FormEvent) => void;
}

export function ClientPortalModals({
  visitNoun,
  itemNoun,
  inventory,
  busy,
  bookOpen,
  onCloseBook,
  bookProject,
  onBookProjectChange,
  bookName,
  onBookNameChange,
  bookPhone,
  onBookPhoneChange,
  bookTime,
  onBookTimeChange,
  bookNotes,
  onBookNotesChange,
  onCreateBooking,
  editBookingOpen,
  onCloseEditBooking,
  editBkProject,
  onEditBkProjectChange,
  editBkTime,
  onEditBkTimeChange,
  editBkStatus,
  onEditBkStatusChange,
  onSaveBookingEdit,
  editLeadOpen,
  onCloseEditLead,
  editLdName,
  onEditLdNameChange,
  editLdPhone,
  onEditLdPhoneChange,
  editLdBudgetMin,
  onEditLdBudgetMinChange,
  editLdBudgetMax,
  onEditLdBudgetMaxChange,
  editLdLocalities,
  onEditLdLocalitiesChange,
  editLdTimeline,
  onEditLdTimelineChange,
  editLdStatus,
  onEditLdStatusChange,
  editLdNotes,
  onEditLdNotesChange,
  onSaveLeadEdit,
  invModalOpen,
  onCloseInvModal,
  invIsEditing,
  invName,
  onInvNameChange,
  invCategory,
  onInvCategoryChange,
  invLocality,
  onInvLocalityChange,
  invArea,
  onInvAreaChange,
  invPrice,
  onInvPriceChange,
  invHighlights,
  onInvHighlightsChange,
  onSaveInventoryItem,
  faqModalOpen,
  onCloseFaqModal,
  faqIsEditing,
  faqQ,
  onFaqQChange,
  faqA,
  onFaqAChange,
  onSaveFaqItem,
}: Props) {
  return (
    <>
      <Modal
        open={bookOpen}
        onClose={onCloseBook}
        title={`Schedule ${visitNoun.slice(0, -1)}`}
      >
        <form onSubmit={onCreateBooking} className="space-y-3.5">
          <div>
            <label htmlFor="client-portal-modals-bookProject" className="block text-xs text-tx-secondary mb-1">{itemNoun}</label>
            <select
              id="client-portal-modals-bookProject"
              value={bookProject}
              onChange={(e) => onBookProjectChange(e.target.value)}
              className="w-full h-9 px-3 rounded-lg border border-portal-border-strong bg-white text-xs"
            >
              {inventory.map((inv) => (
                <option key={inv.project_id} value={inv.name}>
                  {inv.name} ({inv.locality})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="client-portal-modals-bookName" className="block text-xs text-tx-secondary mb-1">Prospect Name</label>
            <input
              type="text"
              required
              id="client-portal-modals-bookName"
              value={bookName}
              onChange={(e) => onBookNameChange(e.target.value)}
              placeholder="Karthik Reddy"
              className="w-full h-9 px-3 rounded-lg border border-portal-border-strong text-xs"
            />
          </div>
          <div>
            <label htmlFor="client-portal-modals-bookPhone" className="block text-xs text-tx-secondary mb-1">Prospect Phone (E.164)</label>
            <input
              type="tel"
              required
              id="client-portal-modals-bookPhone"
              value={bookPhone}
              onChange={(e) => onBookPhoneChange(e.target.value)}
              className="w-full h-9 px-3 rounded-lg border border-portal-border-strong text-xs"
            />
          </div>
          <div>
            <label htmlFor="client-portal-modals-bookTime" className="block text-xs text-tx-secondary mb-1">Scheduled Date &amp; Time</label>
            <input
              type="datetime-local"
              required
              id="client-portal-modals-bookTime"
              value={bookTime}
              onChange={(e) => onBookTimeChange(e.target.value)}
              className="w-full h-9 px-3 rounded-lg border border-portal-border-strong text-xs"
            />
          </div>
          <div>
            <label htmlFor="client-portal-modals-bookNotes" className="block text-xs text-tx-secondary mb-1">Notes</label>
            <input
              type="text"
              id="client-portal-modals-bookNotes"
              value={bookNotes}
              onChange={(e) => onBookNotesChange(e.target.value)}
              placeholder="Corner plot, bank loan check..."
              className="w-full h-9 px-3 rounded-lg border border-portal-border-strong text-xs"
            />
          </div>
          <button
            type="submit"
            disabled={busy}
            className="w-full h-9 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white text-xs font-medium cursor-pointer"
          >
            {busy ? 'Confirming…' : 'Confirm Booking & Notify'}
          </button>
        </form>
      </Modal>

      <Modal
        open={editBookingOpen}
        onClose={onCloseEditBooking}
        title="Modify Booking"
      >
        <form onSubmit={onSaveBookingEdit} className="space-y-3.5 text-xs">
          <div>
            <label htmlFor="client-portal-modals-editBkProject" className="block text-tx-secondary mb-1">{itemNoun}</label>
            <input
              type="text"
              required
              id="client-portal-modals-editBkProject"
              value={editBkProject}
              onChange={(e) => onEditBkProjectChange(e.target.value)}
              className="w-full h-9 px-3 rounded-lg border border-portal-border-strong"
            />
          </div>
          <div>
            <label htmlFor="client-portal-modals-editBkTime" className="block text-tx-secondary mb-1">Scheduled Date &amp; Time</label>
            <input
              type="datetime-local"
              id="client-portal-modals-editBkTime"
              value={editBkTime}
              onChange={(e) => onEditBkTimeChange(e.target.value)}
              className="w-full h-9 px-3 rounded-lg border border-portal-border-strong"
            />
          </div>
          <div>
            <label htmlFor="client-portal-modals-editBkStatus" className="block text-tx-secondary mb-1">Status</label>
            <select
              id="client-portal-modals-editBkStatus"
              value={editBkStatus}
              onChange={(e) => onEditBkStatusChange(e.target.value as BookingConfirmationStatus)}
              className="w-full h-9 px-3 rounded-lg border border-portal-border-strong bg-white"
            >
              <option value="confirmed">confirmed</option>
              <option value="rescheduled">rescheduled</option>
              <option value="completed">completed</option>
              <option value="cancelled">cancelled</option>
            </select>
          </div>
          <button
            type="submit"
            disabled={busy}
            className="w-full h-9 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white font-medium cursor-pointer"
          >
            {busy ? 'Saving…' : 'Save Booking Changes'}
          </button>
        </form>
      </Modal>

      <Modal
        open={editLeadOpen}
        onClose={onCloseEditLead}
        title="Modify Lead"
      >
        <form onSubmit={onSaveLeadEdit} className="space-y-3 text-xs">
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label htmlFor="client-portal-modals-editLdName" className="block text-tx-secondary mb-1">Caller Name</label>
              <input
                type="text"
                required
                id="client-portal-modals-editLdName"
                value={editLdName}
                onChange={(e) => onEditLdNameChange(e.target.value)}
                className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
              />
            </div>
            <div>
              <label htmlFor="client-portal-modals-editLdPhone" className="block text-tx-secondary mb-1">Phone</label>
              <input
                type="text"
                required
                id="client-portal-modals-editLdPhone"
                value={editLdPhone}
                onChange={(e) => onEditLdPhoneChange(e.target.value)}
                className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
              />
            </div>
            <div>
              <label htmlFor="client-portal-modals-editLdBudgetMin" className="block text-tx-secondary mb-1">Min Budget (INR)</label>
              <input
                type="number"
                id="client-portal-modals-editLdBudgetMin"
                value={editLdBudgetMin}
                onChange={(e) => onEditLdBudgetMinChange(e.target.value)}
                className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
              />
            </div>
            <div>
              <label htmlFor="client-portal-modals-editLdBudgetMax" className="block text-tx-secondary mb-1">Max Budget (INR)</label>
              <input
                type="number"
                id="client-portal-modals-editLdBudgetMax"
                value={editLdBudgetMax}
                onChange={(e) => onEditLdBudgetMaxChange(e.target.value)}
                className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label htmlFor="client-portal-modals-editLdLocalities" className="block text-tx-secondary mb-1">Preferred Areas</label>
              <input
                type="text"
                id="client-portal-modals-editLdLocalities"
                value={editLdLocalities}
                onChange={(e) => onEditLdLocalitiesChange(e.target.value)}
                className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
              />
            </div>
            <div>
              <label htmlFor="client-portal-modals-editLdTimeline" className="block text-tx-secondary mb-1">Timeline</label>
              <input
                type="text"
                id="client-portal-modals-editLdTimeline"
                value={editLdTimeline}
                onChange={(e) => onEditLdTimelineChange(e.target.value)}
                className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
              />
            </div>
          </div>
          <div>
            <label htmlFor="client-portal-modals-editLdStatus" className="block text-tx-secondary mb-1">Status</label>
            <select
              id="client-portal-modals-editLdStatus"
              value={editLdStatus}
              onChange={(e) => onEditLdStatusChange(e.target.value as QualificationStatus)}
              className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong bg-white"
            >
              <option value="qualified">qualified</option>
              <option value="nurture">nurture</option>
              <option value="unqualified">unqualified</option>
            </select>
          </div>
          <div>
            <label htmlFor="client-portal-modals-editLdNotes" className="block text-tx-secondary mb-1">Qualification Notes</label>
            <textarea
              rows={2}
              id="client-portal-modals-editLdNotes"
              value={editLdNotes}
              onChange={(e) => onEditLdNotesChange(e.target.value)}
              className="w-full p-2 rounded-lg border border-portal-border-strong"
            />
          </div>
          <button
            type="submit"
            disabled={busy}
            className="w-full h-9 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white font-medium cursor-pointer"
          >
            {busy ? 'Saving…' : 'Save Lead Changes'}
          </button>
        </form>
      </Modal>

      <Modal
        open={invModalOpen}
        onClose={onCloseInvModal}
        title={invIsEditing ? `Edit ${itemNoun}` : `Add ${itemNoun}`}
      >
        <form onSubmit={onSaveInventoryItem} className="space-y-3 text-xs">
          <div>
            <label htmlFor="client-portal-modals-invName" className="block text-tx-secondary mb-1">Name</label>
            <input
              type="text"
              required
              id="client-portal-modals-invName"
              value={invName}
              onChange={(e) => onInvNameChange(e.target.value)}
              className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
            />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <div>
              <label htmlFor="client-portal-modals-invCategory" className="block text-tx-secondary mb-1">Category</label>
              <input
                type="text"
                required
                id="client-portal-modals-invCategory"
                value={invCategory}
                onChange={(e) => onInvCategoryChange(e.target.value)}
                className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
              />
            </div>
            <div>
              <label htmlFor="client-portal-modals-invLocality" className="block text-tx-secondary mb-1">Locality</label>
              <input
                type="text"
                required
                id="client-portal-modals-invLocality"
                value={invLocality}
                onChange={(e) => onInvLocalityChange(e.target.value)}
                className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
              />
            </div>
            <div>
              <label htmlFor="client-portal-modals-invArea" className="block text-tx-secondary mb-1">Area / Duration</label>
              <input
                type="text"
                required
                id="client-portal-modals-invArea"
                value={invArea}
                onChange={(e) => onInvAreaChange(e.target.value)}
                className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
              />
            </div>
            <div>
              <label htmlFor="client-portal-modals-invPrice" className="block text-tx-secondary mb-1">Price Band</label>
              <input
                type="text"
                required
                id="client-portal-modals-invPrice"
                value={invPrice}
                onChange={(e) => onInvPriceChange(e.target.value)}
                className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
              />
            </div>
          </div>
          <div>
            <label htmlFor="client-portal-modals-invHighlights" className="block text-tx-secondary mb-1">Highlights (comma-separated)</label>
            <input
              type="text"
              id="client-portal-modals-invHighlights"
              value={invHighlights}
              onChange={(e) => onInvHighlightsChange(e.target.value)}
              className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
            />
          </div>
          <button
            type="submit"
            disabled={busy}
            className="w-full h-9 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white font-medium cursor-pointer"
          >
            {invIsEditing ? 'Save Item Changes' : 'Add to Catalog'}
          </button>
        </form>
      </Modal>

      <Modal
        open={faqModalOpen}
        onClose={onCloseFaqModal}
        title={faqIsEditing ? 'Edit FAQ' : 'Add FAQ'}
      >
        <form onSubmit={onSaveFaqItem} className="space-y-3 text-xs">
          <div>
            <label htmlFor="client-portal-modals-faqQ" className="block text-tx-secondary mb-1">Question</label>
            <input
              type="text"
              required
              id="client-portal-modals-faqQ"
              value={faqQ}
              onChange={(e) => onFaqQChange(e.target.value)}
              className="w-full h-8 px-2.5 rounded-lg border border-portal-border-strong"
            />
          </div>
          <div>
            <label htmlFor="client-portal-modals-faqA" className="block text-tx-secondary mb-1">Approved Answer</label>
            <textarea
              rows={3}
              required
              id="client-portal-modals-faqA"
              value={faqA}
              onChange={(e) => onFaqAChange(e.target.value)}
              className="w-full p-2 rounded-lg border border-portal-border-strong"
            />
          </div>
          <button
            type="submit"
            disabled={busy}
            className="w-full h-9 rounded-lg bg-sr-indigo-700 hover:bg-sr-indigo-800 disabled:opacity-60 text-white font-medium cursor-pointer"
          >
            {faqIsEditing ? 'Save FAQ' : 'Add FAQ'}
          </button>
        </form>
      </Modal>
    </>
  );
}
