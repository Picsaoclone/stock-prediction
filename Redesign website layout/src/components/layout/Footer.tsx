import React from 'react';
import { Globe, Facebook, Twitter, Instagram, Linkedin } from 'lucide-react';

export const Footer = () => {
  return (
    <footer className="bg-neutral-950/80 backdrop-blur-xl border-t border-white/10 pt-16 pb-8 relative z-10">
      <div className="container mx-auto px-6">
        <div className="grid md:grid-cols-2 lg:grid-cols-4 gap-12 mb-12">
          <div>
            <div className="flex items-center gap-2 mb-6">
              <div className="w-8 h-8 bg-gradient-to-br from-yellow-400 to-yellow-600 rounded-lg flex items-center justify-center">
                <Globe className="text-black w-5 h-5" />
              </div>
              <span className="text-xl font-bold text-white">LUXFIN</span>
            </div>
            <p className="text-neutral-400 text-sm leading-relaxed mb-6">
              Nền tảng giao dịch tài chính hàng đầu dành cho nhà đầu tư chuyên nghiệp. Uy tín, Bảo mật và Đẳng cấp.
            </p>
            <div className="flex gap-4">
              {[Facebook, Twitter, Instagram, Linkedin].map((Icon, idx) => (
                <a key={idx} href="#" className="w-10 h-10 rounded-full bg-neutral-900 flex items-center justify-center text-neutral-400 hover:bg-yellow-500 hover:text-black transition-all">
                  <Icon className="w-5 h-5" />
                </a>
              ))}
            </div>
          </div>

          {[
            {
              title: "Sản phẩm",
              links: ["Thị trường", "Crypto", "Cổ phiếu", "Hàng hóa", "Công cụ phái sinh"]
            },
            {
              title: "Công ty",
              links: ["Về chúng tôi", "Đội ngũ", "Tuyển dụng", "Tin tức", "Liên hệ"]
            },
            {
              title: "Hỗ trợ",
              links: ["Trung tâm trợ giúp", "Phí giao dịch", "Bảo mật", "Điều khoản", "Chính sách"]
            }
          ].map((col, idx) => (
            <div key={idx}>
              <h4 className="text-white font-bold mb-6">{col.title}</h4>
              <ul className="space-y-4">
                {col.links.map((link, lIdx) => (
                  <li key={lIdx}>
                    <a href="#" className="text-neutral-400 hover:text-yellow-500 text-sm transition-colors">
                      {link}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>

        <div className="border-t border-white/5 pt-8 flex flex-col md:flex-row justify-between items-center gap-4">
          <p className="text-neutral-500 text-sm">© 2024 LuxFin Corporation. All rights reserved.</p>
          <div className="flex gap-6">
            <a href="#" className="text-neutral-500 hover:text-white text-sm">Quyền riêng tư</a>
            <a href="#" className="text-neutral-500 hover:text-white text-sm">Điều khoản sử dụng</a>
          </div>
        </div>
      </div>
    </footer>
  );
};
