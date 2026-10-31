import axios from 'axios';
export function apiErrorMessage(error: unknown, fallback: string): string {
  if (!axios.isAxiosError(error)) return error instanceof Error ? error.message : fallback;
  if (!error.response) return 'Không thể kết nối máy chủ. Kiểm tra kết nối rồi thử lại.';
  switch (error.response.status) {
    case 400: return 'Dữ liệu chưa hợp lệ. Kiểm tra các trường và độ dài cho phép.';
    case 401: return 'Phiên đăng nhập đã hết hạn hoặc không hợp lệ. Vui lòng đăng nhập lại.';
    case 403: return 'Bạn không có quyền thực hiện thao tác này.';
    case 404: return 'Sản phẩm không còn tồn tại. Hãy làm mới danh sách.';
    case 409: {
      const message = error.response.data?.message;
      if (message === 'Model code already exists') return 'Mã model đã tồn tại. Vui lòng dùng mã khác.';
      if (typeof message === 'string' && message.includes('support tickets')) return 'Không thể xóa sản phẩm đang được sử dụng trong phiếu hỗ trợ.';
      return 'Dữ liệu bị trùng hoặc đang được sử dụng. Vui lòng kiểm tra lại.';
    }
    case 429: return 'Bạn đã gửi quá nhiều yêu cầu. Vui lòng thử lại sau.';
    default: return fallback;
  }
}
