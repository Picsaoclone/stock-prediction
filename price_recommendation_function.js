// Load Price Recommendations function to insert into index.html

async function loadPriceRecommendations(symbol, analysisData) {
    const section = document.getElementById('priceRecommendationSection');
    const content = document.getElementById('priceRecommendationContent');
    
    section.style.display = 'block';
    content.innerHTML = '<p style="text-align: center; color: var(--text-light); padding: 2rem;">⏳ Đang phân tích điểm vào...</p>';
    
    try {
        // Calculate recommendations based on analysis data
        const currentPrice = analysisData.current_price || 100;
        const predictedChange = analysisData.predicted_change || 0;
        const confidence = analysisData.confidence || 50;
        const signal = analysisData.signal || 'GIỮ';
        
        // Calculate target price (price for profit taking)
        const targetPrice = currentPrice * (1 + (predictedChange / 100) * 0.8);
        
        // Calculate stop loss (2-3% below current price)
        const stopLoss = currentPrice * 0.97;
        
        // Calculate entry points (support levels)
        const entryPoint1 = currentPrice * 0.995; // -0.5%
        const entryPoint2 = currentPrice * 0.99;  // -1%
        const entryPoint3 = currentPrice * 0.985; // -1.5%
        
        // Best trading sessions
        const tradingSessions = [
            { time: '9:00 - 9:30', label: 'Phiên Mở Cửa', description: 'Biến động mạnh, phù hợp giao dịch ngắn hạn' },
            { time: '10:00 - 11:00', label: 'Phiên Sáng', description: 'Thanh khoản tốt, xu hướng rõ ràng' },
            { time: '13:00 - 14:00', label: 'Phiên Chiều', description: 'Ổn định, phù hợp lệnh trung bình' },
            { time: '14:30 - 15:00', label: 'Phiên Đóng Cửa', description: 'Khối lượng lớn, điều chỉnh vị thế' }
        ];
        
        // Determine best session based on signal
        let recommendedSession = 0;
        if (signal.includes('MUA')) recommendedSession = 1; // Morning session
        else if (signal.includes('BÁN')) recommendedSession = 3; // Closing session
        else recommendedSession = 2; // Afternoon session
        
        const html = `
            <div style="display: grid; gap: 1.5rem;">
                <!-- Current Price Card -->
                <div style="background: linear-gradient(135deg, var(--surface-card) 0%, var(--surface-dark) 100%); padding: 1.5rem; border-radius: 0.75rem; border: 1px solid var(--glass-border);">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 1rem;">
                        <h3 style="color: var(--gold); margin: 0; font-size: 1.1rem;">📊 Giá Hiện Tại</h3>
                        <span style="font-size: 1.5rem; font-weight: 700; color: var(--gold);">${currentPrice.toLocaleString()} đ</span>
                    </div>
                    <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 1rem; margin-top: 1rem;">
                        <div style="text-align: center; padding: 0.75rem; background: var(--surface-dark); border-radius: 0.5rem;">
                            <div style="font-size: 0.75rem; color: var(--text-secondary); margin-bottom: 0.25rem;">Tín hiệu</div>
                            <div style="font-size: 1.1rem; font-weight: 700; color: ${signal.includes('MUA') ? 'var(--success)' : signal.includes('BÁN') ? 'var(--danger)' : 'var(--gold)'};">${signal}</div>
                        </div>
                        <div style="text-align: center; padding: 0.75rem; background: var(--surface-dark); border-radius: 0.5rem;">
                            <div style="font-size: 0.75rem; color: var(--text-secondary); margin-bottom: 0.25rem;">Độ tin cậy</div>
                            <div style="font-size: 1.1rem; font-weight: 700; color: ${confidence >= 70 ? 'var(--success)' : confidence >= 50 ? 'var(--gold)' : 'var(--danger)'};">${confidence}%</div>
                        </div>
                    </div>
                </div>
                
                <!-- Target & Stop Loss -->
                <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 1rem;">
                    <div style="background: linear-gradient(135deg, rgba(34, 197, 94, 0.15) 0%, rgba(34, 197, 94, 0.05) 100%); padding: 1.5rem; border-radius: 0.75rem; border: 1px solid rgba(34, 197, 94, 0.3);">
                        <h4 style="color: var(--success); margin: 0 0 0.75rem 0; font-size: 0.95rem;">▲ MỤC TIÊU GIÁ</h4>
                        <div style="font-size: 1.8rem; font-weight: 700; color: var(--success); margin-bottom: 0.5rem;">${targetPrice.toLocaleString()} đ</div>
                        <div style="font-size: 0.85rem; color: var(--text-secondary);">Chốt lời khi đạt mục tiêu (+${(predictedChange * 0.8).toFixed(1)}%)</div>
                    </div>
                    
                    <div style="background: linear-gradient(135deg, rgba(239, 68, 68, 0.15) 0%, rgba(239, 68, 68, 0.05) 100%); padding: 1.5rem; border-radius: 0.75rem; border: 1px solid rgba(239, 68, 68, 0.3);">
                        <h4 style="color: var(--danger); margin: 0 0 0.75rem 0; font-size: 0.95rem;">▼ GIÁ CẮT LỖ</h4>
                        <div style="font-size: 1.8rem; font-weight: 700; color: var(--danger); margin-bottom: 0.5rem;">${stopLoss.toLocaleString()} đ</div>
                        <div style="font-size: 0.85rem; color: var(--text-secondary);">Bán ngay khi giá xuống (-3%)</div>
                    </div>
                </div>
                
                <!-- Entry Points -->
                <div style="background: linear-gradient(135deg, rgba(234, 179, 8, 0.15) 0%, rgba(234, 179, 8, 0.05) 100%); padding: 1.5rem; border-radius: 0.75rem; border: 1px solid rgba(234, 179, 8, 0.3);">
                    <h4 style="color: var(--gold); margin: 0 0 1rem 0; font-size: 1rem;">◆ ĐIỂM VÀO TỐT TRONG NGÀY</h4>
                    <div style="display: grid; gap: 0.75rem;">
                        <div style="display: flex; justify-content: space-between; align-items: center; padding: 0.75rem 1rem; background: var(--surface-card); border-radius: 0.5rem; border-left: 3px solid var(--success);">
                            <span style="color: var(--text-secondary); font-size: 0.9rem;">● Điểm vào 1 (Khuyến nghị)</span>
                            <span style="font-size: 1.1rem; font-weight: 700; color: var(--success);">${entryPoint1.toLocaleString()} đ</span>
                        </div>
                        <div style="display: flex; justify-content: space-between; align-items: center; padding: 0.75rem 1rem; background: var(--surface-card); border-radius: 0.5rem; border-left: 3px solid var(--gold);">
                            <span style="color: var(--text-secondary); font-size: 0.9rem;">◐ Điểm vào 2 (Tốt)</span>
                            <span style="font-size: 1.1rem; font-weight: 700; color: var(--gold);">${entryPoint2.toLocaleString()} đ</span>
                        </div>
                        <div style="display: flex; justify-content: space-between; align-items: center; padding: 0.75rem 1rem; background: var(--surface-card); border-radius: 0.5rem; border-left: 3px solid var(--text-secondary);">
                            <span style="color: var(--text-secondary); font-size: 0.9rem;">○ Điểm vào 3 (Chấp nhận)</span>
                            <span style="font-size: 1.1rem; font-weight: 700; color: var(--text-secondary);">${entryPoint3.toLocaleString()} đ</span>
                        </div>
                    </div>
                </div>
                
                <!-- Best Trading Time -->
                <div style="background: var(--surface-card); padding: 1.5rem; border-radius: 0.75rem; border: 1px solid var(--glass-border);">
                    <h4 style="color: var(--text-primary); margin: 0 0 1rem 0; font-size: 1rem;">🕐 KHUNG GIỜ GIAO DỊCH TỐT NHẤT</h4>
                    <div style="display: grid; gap: 0.5rem;">
                        ${tradingSessions.map((session, idx) => `
                            <div style="display: flex; justify-content: space-between; align-items: center; padding: 0.75rem 1rem; background: ${idx === recommendedSession ? 'linear-gradient(135deg, rgba(234, 179, 8, 0.2) 0%, rgba(234, 179, 8, 0.1) 100%)' : 'var(--surface-dark)'}; border-radius: 0.5rem; border: ${idx === recommendedSession ? '1px solid var(--gold)' : 'none'};">
                                <div>
                                    <div style="font-weight: 600; color: ${idx === recommendedSession ? 'var(--gold)' : 'var(--text-primary)'};">
                                        ${idx === recommendedSession ? '★ ' : ''}${session.label} (${session.time})
                                    </div>
                                    <div style="font-size: 0.8rem; color: var(--text-secondary); margin-top: 0.25rem;">${session.description}</div>
                                </div>
                                ${idx === recommendedSession ? '<span style="color: var(--gold); font-weight: 700;">KHUYẾN NGHỊ</span>' : ''}
                            </div>
                        `).join('')}
                    </div>
                </div>
                
                <!-- Disclaimer -->
                <div style="background: rgba(239, 68, 68, 0.1); padding: 1rem; border-radius: 0.5rem; border: 1px solid rgba(239, 68, 68, 0.3);">
                    <p style="margin: 0; font-size: 0.85rem; color: var(--text-secondary); text-align: center;">
                        ⚠️ <strong style="color: var(--danger);">CẢNH BÁO:</strong> Đây chỉ là khuyến nghị tham khảo dựa trên phân tích kỹ thuật. 
                        Không nên dùng làm lời khuyên đầu tư chính thức. Hãy tự nghiên cứu và chịu trách nhiệm với quyết định của mình.
                    </p>
                </div>
            </div>
        `;
        
        content.innerHTML = html;
        
        // Scroll to recommendation section
        setTimeout(() => {
            section.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }, 500);
        
    } catch (error) {
        console.error('Error loading price recommendations:', error);
        content.innerHTML = '<p style="text-align: center; color: var(--danger); padding: 2rem;">Không thể tải khuyến nghị giá</p>';
    }
}
