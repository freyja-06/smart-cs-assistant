type Props = { page: number; limit: number; total: number; onChange: (page: number) => void; thread?: boolean };

export default function TicketPagination({ page, limit, total, onChange, thread = false }: Props) {
  const pages = Math.max(1, Math.ceil(total / limit));
  if (pages === 1 && page === 1) return null;
  return <nav className="ticket-pagination" aria-label={thread ? 'Phân trang trao đổi' : 'Phân trang phiếu hỗ trợ'}>
    <button type="button" className="secondary-button" disabled={page <= 1} onClick={() => onChange(Math.min(page - 1, pages))}>{thread ? 'Tin mới hơn' : 'Trang trước'}</button>
    <span>Trang {page} / {pages}</span>
    <button type="button" className="secondary-button" disabled={page >= pages} onClick={() => onChange(page + 1)}>{thread ? 'Tin cũ hơn' : 'Trang sau'}</button>
  </nav>;
}
