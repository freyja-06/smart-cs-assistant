import { describe, expect, it } from 'vitest';
import { DocType, ProductCategory } from '../../entities/enums.js';
import {
  ChunkContext,
  ChunkingService,
  DEFAULT_SECTION_TITLE,
  MAX_CHUNK_CHARS,
} from './chunking.service.js';
import { ParsedPage } from './document-parser.service.js';

describe('ChunkingService', () => {
  const service = new ChunkingService();

  const defaultContext: ChunkContext = {
    productModel: 'T2310VBTN',
    category: ProductCategory.WASHING_MACHINE,
    docType: DocType.MANUAL,
    fileName: 'LG_T2310VBTN_Manual.pdf',
  };

  it('keeps a standalone error code with the following error heading', () => {
    const chunks = service.chunk(
      [{ pageNumber: 1, text: 'LỖI VẬT LẠ\nKiểm tra vật lạ.\nOE\nLỖI ĐẦU XẢ NƯỚC\nKiểm tra ống xả.' }],
      defaultContext,
    );
    const drain = chunks.find((chunk) => chunk.content.includes('LỖI ĐẦU XẢ NƯỚC'));
    const previous = chunks.find((chunk) => chunk.content.includes('Kiểm tra vật lạ.'));
    expect(drain?.content).toContain('OE\nLỖI ĐẦU XẢ NƯỚC');
    expect(previous?.content).not.toContain('OE');
  });

  it('keeps multi-code rows and lowercase codes with Vietnamese error headings', () => {
    const chunks = service.chunk(
      [
        {
          pageNumber: 36,
          text: [
            'LỖI VẬT LẠ',
            'Kiểm tra vật lạ trong lồng giặt.',
            'dE dE1 dEz dE4',
            'RÒ RỈ NƯỚC',
            'Kiểm tra đường ống nước.',
            'vs',
            'MẤT ĐIỆN',
            'Kiểm tra nguồn điện.',
            'Note Auto Menu Wash',
          ].join('\n'),
        },
      ],
      defaultContext,
    );

    const water = chunks.find((chunk) => chunk.content.includes('RÒ RỈ NƯỚC'));
    const power = chunks.find((chunk) => chunk.content.includes('MẤT ĐIỆN'));
    expect(water?.content).toContain('dE dE1 dEz dE4\nRÒ RỈ NƯỚC');
    expect(power?.content).toContain('vs\nMẤT ĐIỆN');
    expect(power?.content).toContain('Note Auto Menu Wash');
  });

  it('does not treat ordinary TitleCase words as error-code rows', () => {
    expect(
      (service as unknown as { isStandaloneErrorCodeLine: (line: string) => boolean })
        .isStandaloneErrorCodeLine('Note Auto Menu Wash'),
    ).toBe(false);
  });

  it('should include exactly the 6 required metadata keys with expected values', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 14,
        text: '3. Bảng mã lỗi và cách khắc phục\nMã lỗi IE: Nguồn cấp nước gặp sự cố.',
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    expect(chunks).toHaveLength(1);
    const chunk = chunks[0];

    expect(chunk.chunkIndex).toBe(0);
    expect(chunk.content).toContain('3. Bảng mã lỗi và cách khắc phục');
    expect(chunk.content).toContain('Mã lỗi IE: Nguồn cấp nước gặp sự cố.');

    const metadataKeys = Object.keys(chunk.metadata).sort();
    expect(metadataKeys).toEqual([
      'category',
      'doc_type',
      'file_name',
      'page_number',
      'product_model',
      'section_title',
    ]);

    expect(chunk.metadata).toEqual({
      product_model: 'T2310VBTN',
      category: 'washing_machine',
      doc_type: 'manual',
      page_number: 14,
      file_name: 'LG_T2310VBTN_Manual.pdf',
      section_title: 'Bảng mã lỗi và cách khắc phục',
    });
  });

  it('should set product_model and category to null for no-product context while keeping keys present', () => {
    const noProductContext: ChunkContext = {
      productModel: null,
      category: null,
      docType: DocType.MANUAL,
      fileName: 'general_policy.pdf',
    };

    const pages: ParsedPage[] = [
      {
        pageNumber: 1,
        text: 'Chính sách bảo hành chung cho mọi sản phẩm.',
      },
    ];

    const chunks = service.chunk(pages, noProductContext);

    expect(chunks).toHaveLength(1);
    expect('product_model' in chunks[0].metadata).toBe(true);
    expect('category' in chunks[0].metadata).toBe(true);
    expect(chunks[0].metadata.product_model).toBeNull();
    expect(chunks[0].metadata.category).toBeNull();
    expect(chunks[0].metadata.doc_type).toBe('manual');
    expect(chunks[0].metadata.file_name).toBe('general_policy.pdf');
  });

  it('should detect Vietnamese and English headings, strip numbering, detect ALL-CAPS, and ignore numbered steps without keywords', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 1,
        text: [
          '3. Bảng mã lỗi và cách khắc phục',
          'Nội dung phần mã lỗi tiếng Việt.',
          'Section 4: Installation Guide',
          'English section installation details.',
          '1. Mở nắp máy giặt',
          'Đây là một bước thực hiện, không phải tiêu đề mục.',
          'QUY TRÌNH KIỂM TRA',
          'Nội dung trong mục viết hoa toàn bộ.',
        ].join('\n'),
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    expect(chunks).toHaveLength(3);

    // Section 1: Vietnamese heading with stripped numbering
    expect(chunks[0].metadata.section_title).toBe('Bảng mã lỗi và cách khắc phục');
    expect(chunks[0].content).toContain('3. Bảng mã lỗi và cách khắc phục');
    expect(chunks[0].content).toContain('Nội dung phần mã lỗi tiếng Việt.');

    // Section 2: English heading with stripped numbering and prefix
    expect(chunks[1].metadata.section_title).toBe('Installation Guide');
    expect(chunks[1].content).toContain('Section 4: Installation Guide');
    expect(chunks[1].content).toContain('English section installation details.');
    // Step "1. Mở nắp máy giặt" is NOT a heading; belongs to Section 2
    expect(chunks[1].content).toContain('1. Mở nắp máy giặt');
    expect(chunks[1].content).toContain('Đây là một bước thực hiện, không phải tiêu đề mục.');

    // Section 3: ALL-CAPS heading
    expect(chunks[2].metadata.section_title).toBe('QUY TRÌNH KIỂM TRA');
    expect(chunks[2].content).toContain('QUY TRÌNH KIỂM TRA');
    expect(chunks[2].content).toContain('Nội dung trong mục viết hoa toàn bộ.');
  });

  it('should not treat instruction steps containing keywords mid-phrase as headings and preserve section_title across pages', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 1,
        text: [
          '1. Hướng dẫn sử dụng',
          'Bắt đầu các bước vận hành thiết bị.',
          '1. Nhấn nút để bắt đầu vận hành',
          'Bấm nút Start để vận hành máy',
          'Press the button to start operation',
          'Kiểm tra mã lỗi trên màn hình',
          'Hoàn tất quá trình cài đặt ban đầu.',
        ].join('\n'),
      },
      {
        pageNumber: 2,
        text: 'Nội dung tiếp theo của phần hướng dẫn sử dụng.',
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    expect(chunks).toHaveLength(2);
    // Page 1 chunk retains "Hướng dẫn sử dụng" section_title and includes all step lines
    expect(chunks[0].metadata.section_title).toBe('Hướng dẫn sử dụng');
    expect(chunks[0].metadata.page_number).toBe(1);
    expect(chunks[0].content).toContain('1. Nhấn nút để bắt đầu vận hành');
    expect(chunks[0].content).toContain('Bấm nút Start để vận hành máy');
    expect(chunks[0].content).toContain('Press the button to start operation');
    expect(chunks[0].content).toContain('Kiểm tra mã lỗi trên màn hình');

    // Page 2 chunk continues with "Hướng dẫn sử dụng" section_title
    expect(chunks[1].metadata.section_title).toBe('Hướng dẫn sử dụng');
    expect(chunks[1].metadata.page_number).toBe(2);
    expect(chunks[1].content).toContain('Nội dung tiếp theo của phần hướng dẫn sử dụng.');
  });

  it('should recognize headings starting with section keywords and strip numbering or prefixes', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 1,
        text: [
          '3. Bảng mã lỗi và cách khắc phục',
          'Nội dung phần bảng mã lỗi.',
          'Hướng dẫn lắp đặt',
          'Nội dung phần lắp đặt thiết bị.',
          'Error Codes & Troubleshooting',
          'Content for error codes and troubleshooting.',
          '2.1 Thông số kỹ thuật',
          'Kích thước và công suất thiết bị.',
          'Chương 3: Bảo hành',
          'Chính sách bảo hành sản phẩm.',
          'Safety Warnings',
          'Important safety instructions.',
        ].join('\n'),
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    expect(chunks).toHaveLength(6);
    expect(chunks[0].metadata.section_title).toBe('Bảng mã lỗi và cách khắc phục');
    expect(chunks[1].metadata.section_title).toBe('Hướng dẫn lắp đặt');
    expect(chunks[2].metadata.section_title).toBe('Error Codes & Troubleshooting');
    expect(chunks[3].metadata.section_title).toBe('Thông số kỹ thuật');
    expect(chunks[4].metadata.section_title).toBe('Bảo hành');
    expect(chunks[5].metadata.section_title).toBe('Safety Warnings');
  });

  it('should assign DEFAULT_SECTION_TITLE (General) to text before the first heading', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 1,
        text: [
          'Lời nói đầu của tài liệu hướng dẫn.',
          'Thông tin chung về nhà sản xuất.',
          '1. Thông số kỹ thuật',
          'Công suất: 1200W.',
        ].join('\n'),
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    expect(chunks).toHaveLength(2);
    expect(chunks[0].metadata.section_title).toBe(DEFAULT_SECTION_TITLE);
    expect(chunks[0].content).toContain('Lời nói đầu của tài liệu hướng dẫn.');

    expect(chunks[1].metadata.section_title).toBe('Thông số kỹ thuật');
    expect(chunks[1].content).toContain('Công suất: 1200W.');
  });

  it('should handle sections spanning across two pages with consistent section_title and distinct page_numbers', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 14,
        text: '3. Bảng mã lỗi và cách khắc phục\nMã lỗi IE: Kiểm tra vòi nước.',
      },
      {
        pageNumber: 15,
        text: 'Mã lỗi OE: Kiểm tra ống thoát nước.',
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    expect(chunks).toHaveLength(2);

    expect(chunks[0].metadata.section_title).toBe('Bảng mã lỗi và cách khắc phục');
    expect(chunks[0].metadata.page_number).toBe(14);
    expect(chunks[0].content).toContain('Mã lỗi IE: Kiểm tra vòi nước.');

    expect(chunks[1].metadata.section_title).toBe('Bảng mã lỗi và cách khắc phục');
    expect(chunks[1].metadata.page_number).toBe(15);
    expect(chunks[1].content).toContain('Mã lỗi OE: Kiểm tra ống thoát nước.');
  });

  it('should split long sections into sub-chunks <= 1200 chars with overlapping text preserving metadata', () => {
    const paragraph =
      'Hướng dẫn bảo trì định kỳ máy giặt nhằm đảm bảo thiết bị hoạt động ổn định và bền bỉ theo thời gian. ';
    let longContent = '1. Hướng dẫn sử dụng\n';
    while (longContent.length < 3200) {
      longContent += paragraph;
    }

    const pages: ParsedPage[] = [
      {
        pageNumber: 5,
        text: longContent,
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    expect(chunks.length).toBeGreaterThan(1);

    for (let i = 0; i < chunks.length; i++) {
      const c = chunks[i];
      expect(c.content.length).toBeLessThanOrEqual(MAX_CHUNK_CHARS);
      expect(c.metadata.section_title).toBe('Hướng dẫn sử dụng');
      expect(c.metadata.page_number).toBe(5);

      if (i > 0) {
        const prevChunk = chunks[i - 1];
        // Consecutive chunks must share overlapping text: end of chunk N appears at start of chunk N+1
        const overlapSnippet = c.content.slice(0, 60);
        expect(prevChunk.content).toContain(overlapSnippet);
      }
    }
  });

  it('should not create tiny redundant chunks when the only space is near the beginning (reviewer repro)', () => {
    const text = 'abc ' + 'x'.repeat(2400);
    const pages: ParsedPage[] = [{ pageNumber: 1, text }];

    const chunks = service.chunk(pages, defaultContext);

    // Number of chunks is small (<= 3)
    expect(chunks.length).toBeLessThanOrEqual(3);
    expect(chunks.length).toBeGreaterThanOrEqual(1);

    // Every chunk <= 1200 chars
    for (const chunk of chunks) {
      expect(chunk.content.length).toBeLessThanOrEqual(MAX_CHUNK_CHARS);
    }

    // No chunk is a suffix/substring of the previous chunk (no "abc", "bc", "c" junk)
    const contents = chunks.map((c) => c.content);
    expect(contents).not.toContain('abc');
    expect(contents).not.toContain('bc');
    expect(contents).not.toContain('c');

    // First chunk starts with abc, last chunk ends with x
    expect(chunks[0].content.startsWith('abc')).toBe(true);
    expect(chunks[chunks.length - 1].content.endsWith('x')).toBe(true);
  });

  it('should split long text with no spaces by hard-cutting with overlap in <= 4 chunks', () => {
    const text = 'x'.repeat(3000);
    const pages: ParsedPage[] = [{ pageNumber: 1, text }];

    const chunks = service.chunk(pages, defaultContext);

    // <= 4 chunks
    expect(chunks.length).toBeLessThanOrEqual(4);
    expect(chunks.length).toBeGreaterThanOrEqual(1);

    // Every chunk <= 1200 chars
    for (const chunk of chunks) {
      expect(chunk.content.length).toBeLessThanOrEqual(MAX_CHUNK_CHARS);
    }

    // Consecutive chunks overlap
    for (let i = 1; i < chunks.length; i++) {
      const prevChunk = chunks[i - 1];
      const currChunk = chunks[i];
      const overlapSnippet = currChunk.content.slice(0, 60);
      expect(prevChunk.content).toContain(overlapSnippet);
    }
  });

  it('should never merge text from two different sections into the same chunk', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 1,
        text: [
          '1. Thông số kỹ thuật',
          'Điện áp: 220V - 50Hz. Khối lượng: 8.5kg.',
          '2. Hướng dẫn lắp đặt',
          'Đặt thiết bị trên bề mặt phẳng, chắc chắn.',
        ].join('\n'),
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    expect(chunks).toHaveLength(2);

    expect(chunks[0].metadata.section_title).toBe('Thông số kỹ thuật');
    expect(chunks[0].content).toContain('Điện áp: 220V - 50Hz');
    expect(chunks[0].content).not.toContain('Đặt thiết bị trên bề mặt phẳng');

    expect(chunks[1].metadata.section_title).toBe('Hướng dẫn lắp đặt');
    expect(chunks[1].content).toContain('Đặt thiết bị trên bề mặt phẳng');
    expect(chunks[1].content).not.toContain('Điện áp: 220V - 50Hz');
  });

  it('should number chunkIndex sequentially 0..n-1 across the entire document', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 1,
        text: '1. Giới thiệu\nThông tin ban đầu.',
      },
      {
        pageNumber: 2,
        text: '2. Cảnh báo an toàn\nKhông chạm tay ướt vào dây điện.',
      },
      {
        pageNumber: 3,
        text: '3. Phụ kiện\nDanh sách phụ kiện kèm theo máy.',
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    expect(chunks).toHaveLength(3);
    expect(chunks.map((c) => c.chunkIndex)).toEqual([0, 1, 2]);
  });

  it('should return empty array for empty input or whitespace-only pages', () => {
    expect(service.chunk([], defaultContext)).toEqual([]);
    expect(service.chunk([{ pageNumber: 1, text: '' }], defaultContext)).toEqual([]);
    expect(
      service.chunk(
        [
          { pageNumber: 1, text: '   \n  \t  \n  ' },
          { pageNumber: 2, text: '' },
        ],
        defaultContext,
      ),
    ).toEqual([]);
  });

  it('should ignore running header lines repeated across pages (with page numbers) as section titles and drop them from chunk content', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 1,
        text: '1 TÊN TÀI LIỆU SẢN PHẨM\n1. Giới thiệu\nNội dung giới thiệu trang đầu tiên.',
      },
      {
        pageNumber: 2,
        text: '2 TÊN TÀI LIỆU SẢN PHẨM\nNội dung tiếp theo của phần giới thiệu.',
      },
      {
        pageNumber: 3,
        text: '3 TÊN TÀI LIỆU SẢN PHẨM\n2. Hướng dẫn sử dụng\nCác bước vận hành thiết bị.',
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    expect(chunks.length).toBeGreaterThanOrEqual(2);
    const sectionTitles = new Set(chunks.map((c) => c.metadata.section_title));
    expect(sectionTitles).toContain('Giới thiệu');
    expect(sectionTitles).toContain('Hướng dẫn sử dụng');
    expect(sectionTitles).not.toContain('TÊN TÀI LIỆU SẢN PHẨM');

    for (const chunk of chunks) {
      expect(chunk.content).not.toContain('TÊN TÀI LIỆU SẢN PHẨM');
    }

    expect(chunks.some((c) => c.content.includes('Nội dung giới thiệu trang đầu tiên.'))).toBe(true);
    expect(chunks.some((c) => c.content.includes('Nội dung tiếp theo của phần giới thiệu.'))).toBe(true);
    expect(chunks.some((c) => c.content.includes('Các bước vận hành thiết bị.'))).toBe(true);
  });

  it('should not treat lowercase-starting wrapped lines with a keyword as headings', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 1,
        text: [
          '1. Hướng dẫn sử dụng',
          'Người dùng cần chú ý kiểm tra máy trước khi thao tác.',
          'bảo trì có thể dễ dàng tiếp cận được thiết bị nếu tuân thủ chỉ dẫn.',
          'vận hành này cùng với sách hướng dẫn an toàn riêng đi kèm.',
          'hướng dẫn sử dụng này để làm khoai tây chiên giòn.',
          'bảo hành của nhà sản xuất hoặc đại lý ủy quyền.',
        ].join('\n'),
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    expect(chunks).toHaveLength(1);
    expect(chunks[0].metadata.section_title).toBe('Hướng dẫn sử dụng');
    expect(chunks[0].content).toContain('bảo trì có thể dễ dàng');
    expect(chunks[0].content).toContain('vận hành này cùng với');
    expect(chunks[0].content).toContain('hướng dẫn sử dụng này để làm');
    expect(chunks[0].content).toContain('bảo hành của nhà sản xuất');
  });

  it('should not treat CẢNH BÁO, WARNING, and LƯU Ý callouts as headings, keeping them inside current section', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 1,
        text: [
          '1. Hướng dẫn sử dụng',
          'Nội dung phần hướng dẫn.',
          'CẢNH BÁO',
          'Không chạm tay vào bề mặt nóng.',
          'LƯU Ý',
          'Đặt máy trên mặt phẳng.',
          'THẬN TRỌNG',
          'Ngắt nguồn điện trước khi tháo rời.',
          'WARNING',
          'High voltage inside.',
          'CAUTION',
          'Do not expose to moisture.',
          'NOTE',
          'Clean filters regularly.',
        ].join('\n'),
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    expect(chunks).toHaveLength(1);
    expect(chunks[0].metadata.section_title).toBe('Hướng dẫn sử dụng');
    expect(chunks[0].content).toContain('CẢNH BÁO');
    expect(chunks[0].content).toContain('LƯU Ý');
    expect(chunks[0].content).toContain('THẬN TRỌNG');
    expect(chunks[0].content).toContain('WARNING');
    expect(chunks[0].content).toContain('CAUTION');
    expect(chunks[0].content).toContain('NOTE');
  });

  it('should not treat AUTO, OFF/ON, CS-XU9BKH-8, or dimensions like W 651 D 680 H 1060 as headings', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 1,
        text: [
          '1. Hướng dẫn sử dụng',
          'Các nút bấm chức năng trên điều khiển:',
          'AUTO',
          'OFF/ON',
          'QUIET',
          'Mã model tương thích:',
          'CS-XU9BKH-8',
          'ACXF55-40121',
          'Kích thước máy:',
          'W 651 D 680 H 1060',
          'Bảng dữ liệu đo lường lặp lại:',
          'DBT WBT DBT WBT',
        ].join('\n'),
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    expect(chunks).toHaveLength(1);
    expect(chunks[0].metadata.section_title).toBe('Hướng dẫn sử dụng');
    expect(chunks[0].content).toContain('AUTO');
    expect(chunks[0].content).toContain('OFF/ON');
    expect(chunks[0].content).toContain('QUIET');
    expect(chunks[0].content).toContain('CS-XU9BKH-8');
    expect(chunks[0].content).toContain('W 651 D 680 H 1060');
    expect(chunks[0].content).toContain('DBT WBT DBT WBT');
  });

  it('should reject table-of-contents lines with dot leaders or page numbers from becoming headings', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 1,
        text: [
          'MỤC LỤC TÀI LIỆU',
          'Vệ sinh Máy Điều hòa ..........8',
          'Troubleshooting .............19-21',
          'How to Use ....................14-16',
          'Xử lý sự cố 20',
          '1. Thông số kỹ thuật',
          'Điện áp: 220V - 50Hz.',
        ].join('\n'),
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    const titles = chunks.map((c) => c.metadata.section_title);
    expect(titles).not.toContain('Vệ sinh Máy Điều hòa ..........8');
    expect(titles).not.toContain('Troubleshooting .............19-21');
    expect(titles).not.toContain('How to Use ....................14-16');
    expect(titles).not.toContain('Xử lý sự cố 20');
    expect(titles).toContain('Thông số kỹ thuật');
  });

  it('should not drop captions with numbers unrelated to the page number (e.g. Hình 1, Hình 2) as running headers', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 10,
        text: '1. Hướng dẫn lắp đặt\nNội dung hướng dẫn lắp ráp ban đầu.\nHình 1\nSơ đồ lắp ráp chân đế thiết bị.',
      },
      {
        pageNumber: 11,
        text: 'Tiếp tục quy trình nối dây điện vào nguồn.\nHình 2\nSơ đồ bảng mạch cấp nguồn.',
      },
      {
        pageNumber: 12,
        text: 'Kiểm tra đường ống dẫn nước trước khi chạy.\nHình 3\nSơ đồ đường ống xả.',
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    const allContent = chunks.map((c) => c.content).join('\n');
    expect(allContent).toContain('Hình 1');
    expect(allContent).toContain('Hình 2');
    expect(allContent).toContain('Hình 3');
  });

  it('should reject titles that start with parentheses or have unbalanced parentheses', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 1,
        text: [
          '1. Hướng dẫn sử dụng',
          'Nội dung phần điều khiển.',
          'NHIỆT ĐỘ), TEMP DOWN',
          'Thao tác cài đặt nhiệt độ phòng.',
          '(NGUỒN) (HẸN GIỜ) (ECO) (Chỉ báo',
          'Các đèn hiển thị trên màn hình.',
        ].join('\n'),
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    expect(chunks).toHaveLength(1);
    expect(chunks[0].metadata.section_title).toBe('Hướng dẫn sử dụng');
    expect(chunks[0].content).toContain('NHIỆT ĐỘ), TEMP DOWN');
    expect(chunks[0].content).toContain('(NGUỒN) (HẸN GIỜ) (ECO) (Chỉ báo');
  });

  it('should reject titles composed mostly of single-letter tokens with average letters per word < 2', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 1,
        text: [
          '1. Giới thiệu',
          'Mô tả các bộ phận trên sơ đồ:',
          'J H I',
          'Chi tiết linh kiện máy.',
        ].join('\n'),
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    expect(chunks).toHaveLength(1);
    expect(chunks[0].metadata.section_title).toBe('Giới thiệu');
    expect(chunks[0].content).toContain('J H I');
  });

  it('should reject ALL-CAPS candidate headings that contain lowercase letters in words', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 1,
        text: [
          '1. Hướng dẫn sử dụng',
          'DRY iAUTO-X COOL',
          'Chế độ làm mát nâng cao.',
          'Ở chế độ COOL (LÀM LẠNH)',
          'Nhiệt độ cài đặt mặc định.',
          'ON (BẬT) hay TIMER',
          'Hẹn giờ bật tắt máy.',
        ].join('\n'),
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    expect(chunks).toHaveLength(1);
    expect(chunks[0].metadata.section_title).toBe('Hướng dẫn sử dụng');
    expect(chunks[0].content).toContain('DRY iAUTO-X COOL');
    expect(chunks[0].content).toContain('Ở chế độ COOL (LÀM LẠNH)');
    expect(chunks[0].content).toContain('ON (BẬT) hay TIMER');
  });

  it('should require ALL-CAPS headings to have >= 2 words outside parentheses', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 1,
        text: [
          '1. Hướng dẫn sử dụng',
          'QUIET (YÊN TĨNH)',
          'Nút chọn chế độ yên tĩnh.',
          'FAN SPEED (TỐC ĐỘ QUẠT)',
          'Nút điều chỉnh tốc độ quạt gió.',
          'LỖI CỬA',
          'Mô tả lỗi đóng mở cửa.',
        ].join('\n'),
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    const titles = chunks.map((c) => c.metadata.section_title);
    expect(titles).not.toContain('QUIET (YÊN TĨNH)');
    expect(titles).toContain('FAN SPEED (TỐC ĐỘ QUẠT)');
    expect(titles).toContain('LỖI CỬA');
  });

  it('should reject TIẾNG VIỆT and ENGLISH language labels from becoming headings even without repeating', () => {
    const pages: ParsedPage[] = [
      {
        pageNumber: 1,
        text: [
          'HƯỚNG DẪN SỬ DỤNG',
          'TIẾNG VIỆT',
          'Nội dung tài liệu tiếng Việt.',
          'ENGLISH',
          'English section content.',
        ].join('\n'),
      },
    ];

    const chunks = service.chunk(pages, defaultContext);

    const titles = chunks.map((c) => c.metadata.section_title);
    expect(titles).not.toContain('TIẾNG VIỆT');
    expect(titles).not.toContain('ENGLISH');
    expect(titles).toContain('HƯỚNG DẪN SỬ DỤNG');
  });
});
