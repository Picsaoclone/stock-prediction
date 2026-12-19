"""
Price Zones Engine - Phân tích vùng giá mua/bán
Sử dụng vnstock_ta để tính toán các vùng giá kỹ thuật
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional
from dataclasses import dataclass
import os

# Import vnstock_ta premium (disable on Railway due to vnii licensing issues)
VNSTOCK_TA_AVAILABLE = False
if not os.environ.get('RAILWAY_ENVIRONMENT'):
    try:
        from vnstock_ta import Indicator
        VNSTOCK_TA_AVAILABLE = True
        print("✅ vnstock_ta (Premium) đã sẵn sàng")
    except (ImportError, SystemExit, Exception) as e:
        print(f"⚠️ vnstock_ta không khả dụng: {e}")
else:
    print("⚠️ vnstock_ta disabled on Railway (vnii licensing)")


@dataclass
class PriceZone:
    """Thông tin vùng giá"""
    zone_type: str  # "STRONG_BUY", "BUY", "HOLD", "SELL", "STRONG_SELL"
    price_range: tuple  # (min_price, max_price)
    confidence: int  # 0-100%
    indicators: List[str]  # Các chỉ báo hỗ trợ
    description: str


class PriceZonesEngine:
    """Phân tích vùng giá mua/bán với vnstock_ta"""
    
    def __init__(self):
        self.ta_available = VNSTOCK_TA_AVAILABLE
    
    def analyze_price_zones(self, df: pd.DataFrame) -> Dict:
        """
        Phân tích vùng giá từ dữ liệu lịch sử
        
        Args:
            df: DataFrame với cột ['time', 'open', 'high', 'low', 'close', 'volume']
            
        Returns:
            Dict chứa các vùng giá và khuyến nghị
        """
        if not self.ta_available:
            return self._fallback_analysis(df)
        
        try:
            # Khởi tạo Indicator với dữ liệu
            ta = Indicator(df)
            
            # Tính các chỉ báo chính
            bbands = ta.bbands(length=20, std=2)  # Bollinger Bands
            psar = ta.psar(af0=0.02, af=0.02, max_af=0.2)  # Parabolic SAR
            supertrend = ta.supertrend(length=10, multiplier=3)  # SuperTrend
            rsi = ta.rsi(length=14)  # RSI
            
            # Lấy giá hiện tại
            current_price = df['close'].iloc[-1]
            current_high = df['high'].iloc[-1]
            current_low = df['low'].iloc[-1]
            
            # Lấy các giá trị chỉ báo mới nhất
            bb_upper = bbands['BBU_20_2.0'].iloc[-1]
            bb_middle = bbands['BBM_20_2.0'].iloc[-1]
            bb_lower = bbands['BBL_20_2.0'].iloc[-1]
            
            psar_value = psar['PSARl_0.02_0.2'].iloc[-1] if pd.notna(psar['PSARl_0.02_0.2'].iloc[-1]) else psar['PSARs_0.02_0.2'].iloc[-1]
            psar_trend = "UP" if pd.notna(psar['PSARl_0.02_0.2'].iloc[-1]) else "DOWN"
            
            st_value = supertrend['SUPERT_10_3.0'].iloc[-1]
            st_direction = supertrend['SUPERTd_10_3.0'].iloc[-1]  # 1 = UP, -1 = DOWN
            
            # RSI có thể là Series hoặc DataFrame
            if isinstance(rsi, pd.Series):
                rsi_value = rsi.iloc[-1]
            elif isinstance(rsi, pd.DataFrame):
                # Nếu là DataFrame, tìm column RSI
                if 'RSI_14' in rsi.columns:
                    rsi_value = rsi['RSI_14'].iloc[-1]
                elif 'rsi_14' in rsi.columns:
                    rsi_value = rsi['rsi_14'].iloc[-1]
                elif 'rsi' in rsi.columns:
                    rsi_value = rsi['rsi'].iloc[-1]
                else:
                    rsi_value = rsi.iloc[-1, 0]
            else:
                rsi_value = 50  # Default fallback
            
            # Xác định vùng giá
            zones = []
            
            # VÙNG MUA MẠNH: Giá gần Bollinger Lower + PSAR đảo chiều lên + RSI < 30
            if (current_price <= bb_lower * 1.02 and 
                psar_trend == "UP" and 
                rsi_value < 35):
                zones.append(PriceZone(
                    zone_type="STRONG_BUY",
                    price_range=(bb_lower * 0.98, bb_lower * 1.02),
                    confidence=85,
                    indicators=["Bollinger Lower", "PSAR Up", f"RSI {rsi_value:.1f}"],
                    description=f"Vùng mua mạnh: Giá chạm Bollinger Lower ({bb_lower:.0f}), PSAR đảo chiều lên, RSI quá bán"
                ))
            
            # VÙNG MUA: Giá giữa Bollinger Lower và Middle + RSI < 50
            elif (bb_lower < current_price < bb_middle and 
                  rsi_value < 50 and
                  st_direction == 1):
                zones.append(PriceZone(
                    zone_type="BUY",
                    price_range=(bb_lower, bb_middle),
                    confidence=70,
                    indicators=["Bollinger Band", f"RSI {rsi_value:.1f}", "SuperTrend Up"],
                    description=f"Vùng mua: Giá trong kênh Bollinger ({bb_lower:.0f}-{bb_middle:.0f}), xu hướng tăng"
                ))
            
            # VÙNG BÁN: Giá giữa Bollinger Middle và Upper + RSI > 50
            elif (bb_middle < current_price < bb_upper and 
                  rsi_value > 50 and
                  st_direction == -1):
                zones.append(PriceZone(
                    zone_type="SELL",
                    price_range=(bb_middle, bb_upper),
                    confidence=70,
                    indicators=["Bollinger Band", f"RSI {rsi_value:.1f}", "SuperTrend Down"],
                    description=f"Vùng bán: Giá trong kênh Bollinger ({bb_middle:.0f}-{bb_upper:.0f}), xu hướng giảm"
                ))
            
            # VÙNG BÁN MẠNH: Giá gần Bollinger Upper + PSAR đảo chiều xuống + RSI > 70
            elif (current_price >= bb_upper * 0.98 and 
                  psar_trend == "DOWN" and 
                  rsi_value > 65):
                zones.append(PriceZone(
                    zone_type="STRONG_SELL",
                    price_range=(bb_upper * 0.98, bb_upper * 1.02),
                    confidence=85,
                    indicators=["Bollinger Upper", "PSAR Down", f"RSI {rsi_value:.1f}"],
                    description=f"Vùng bán mạnh: Giá chạm Bollinger Upper ({bb_upper:.0f}), PSAR đảo chiều xuống, RSI quá mua"
                ))
            
            # VÙNG GIỮ: Không có tín hiệu rõ ràng
            else:
                zones.append(PriceZone(
                    zone_type="HOLD",
                    price_range=(bb_lower, bb_upper),
                    confidence=60,
                    indicators=["Bollinger Band", f"RSI {rsi_value:.1f}"],
                    description=f"Vùng trung tính: Chưa có tín hiệu mạnh, theo dõi vùng {bb_lower:.0f}-{bb_upper:.0f}"
                ))
            
            # Tạo khuyến nghị giao dịch chi tiết
            trading_advice = self._generate_trading_advice(
                zones[0] if zones else None,
                current_price,
                bb_upper,
                bb_middle,
                bb_lower,
                rsi_value,
                psar_trend,
                st_direction
            )
            
            # Tạo kết quả
            result = {
                "current_price": float(current_price),
                "zones": [
                    {
                        "type": z.zone_type,
                        "price_range": {
                            "min": float(z.price_range[0]),
                            "max": float(z.price_range[1])
                        },
                        "confidence": z.confidence,
                        "indicators": z.indicators,
                        "description": z.description
                    }
                    for z in zones
                ],
                "technical_levels": {
                    "bollinger_upper": float(bb_upper),
                    "bollinger_middle": float(bb_middle),
                    "bollinger_lower": float(bb_lower),
                    "psar": float(psar_value),
                    "psar_trend": psar_trend,
                    "supertrend": float(st_value),
                    "supertrend_direction": "UP" if st_direction == 1 else "DOWN",
                    "rsi": float(rsi_value)
                },
                "recommendation": zones[0].zone_type if zones else "HOLD",
                "trading_advice": trading_advice
            }
            
            return result
            
        except Exception as e:
            print(f"❌ Lỗi phân tích vùng giá: {e}")
            return self._fallback_analysis(df)
    
    def _generate_trading_advice(self, zone, current_price, bb_upper, bb_middle, bb_lower, rsi, psar_trend, st_direction):
        """Tạo khuyến nghị giao dịch chi tiết"""
        advice = {
            "action": "",
            "entry_price": None,
            "stop_loss": None,
            "take_profit": None,
            "risk_level": "",
            "rationale": "",
            "caution": ""
        }
        
        if not zone:
            return advice
        
        zone_type = zone.zone_type
        
        if zone_type == "STRONG_BUY":
            advice["action"] = "🟢 MUA MẠNH"
            advice["entry_price"] = f"{bb_lower * 0.99:.2f} - {bb_lower * 1.01:.2f}"
            advice["stop_loss"] = f"{bb_lower * 0.97:.2f} (3% dưới vùng mua)"
            advice["take_profit"] = f"{bb_middle:.2f} (target 1) → {bb_upper:.2f} (target 2)"
            advice["risk_level"] = "Thấp - An toàn"
            advice["rationale"] = f"Giá đang ở đáy Bollinger Band với RSI quá bán ({rsi:.0f}). PSAR đảo chiều lên cho thấy xu hướng tăng bắt đầu."
            advice["caution"] = "Nên chia nhỏ lệnh mua (DCA) và đợi xác nhận tăng trong 1-2 phiên."
        
        elif zone_type == "BUY":
            advice["action"] = "🟢 MUA"
            advice["entry_price"] = f"{bb_lower * 1.01:.2f} - {bb_middle * 0.95:.2f}"
            advice["stop_loss"] = f"{bb_lower * 0.96:.2f} (4% dưới Bollinger Lower)"
            advice["take_profit"] = f"{bb_middle:.2f} (target 1) → {bb_upper * 0.95:.2f} (target 2)"
            advice["risk_level"] = "Trung bình"
            advice["rationale"] = f"Giá trong vùng hấp dẫn giữa Bollinger Lower và Middle. SuperTrend đang cho tín hiệu {'tăng' if st_direction == 1 else 'giảm'}."
            advice["caution"] = "Theo dõi volume: volume tăng mạnh là dấu hiệu tốt để vào lệnh."
        
        elif zone_type == "HOLD":
            advice["action"] = "⏸️ GIỮ/CHỜ"
            advice["entry_price"] = "Chưa có vùng giá lý tưởng"
            advice["stop_loss"] = f"{bb_lower * 0.98:.2f} nếu đã nắm giữ"
            advice["take_profit"] = f"{bb_upper:.2f} nếu đã nắm giữ"
            advice["risk_level"] = "Trung tính"
            advice["rationale"] = f"Giá đang trong vùng trung tính, chưa có tín hiệu rõ ràng. RSI ở mức {rsi:.0f}."
            advice["caution"] = "Nên chờ giá về gần Bollinger Lower để mua hoặc chạm Upper để bán."
        
        elif zone_type == "SELL":
            advice["action"] = "🔴 BÁN"
            advice["entry_price"] = f"{bb_middle * 1.05:.2f} - {bb_upper * 0.98:.2f}"
            advice["stop_loss"] = f"{bb_upper * 1.02:.2f} (2% trên Bollinger Upper)"
            advice["take_profit"] = f"{bb_middle:.2f} (chốt 50%) → {bb_lower:.2f} (chốt hết)"
            advice["risk_level"] = "Trung bình"
            advice["rationale"] = f"Giá gần Bollinger Upper với RSI {rsi:.0f}. SuperTrend đang {'giảm' if st_direction == -1 else 'tăng'}."
            advice["caution"] = "Nếu đang nắm giữ, nên chốt lời dần. Nếu chưa có, đợi pullback để mua."
        
        elif zone_type == "STRONG_SELL":
            advice["action"] = "🔴 BÁN MẠNH"
            advice["entry_price"] = "Không nên mua ở vùng này"
            advice["stop_loss"] = "N/A"
            advice["take_profit"] = f"{bb_middle:.2f} (chốt ngay) → {bb_lower:.2f} (vùng mua lại)"
            advice["risk_level"] = "Cao - Nguy hiểm"
            advice["rationale"] = f"Giá đã chạm Bollinger Upper với RSI quá mua ({rsi:.0f}). PSAR đảo chiều xuống báo hiệu điều chỉnh."
            advice["caution"] = "⚠️ Nếu đang nắm giữ, NÊN CHỐT LỜI NGAY. Rủi ro điều chỉnh giá cao."
        
        return advice
    
    def _fallback_analysis(self, df: pd.DataFrame) -> Dict:
        """Phân tích cơ bản khi không có vnstock_ta"""
        current_price = df['close'].iloc[-1]
        
        # Tính Bollinger Bands thủ công
        sma_20 = df['close'].rolling(window=20).mean().iloc[-1]
        std_20 = df['close'].rolling(window=20).std().iloc[-1]
        bb_upper = sma_20 + (2 * std_20)
        bb_lower = sma_20 - (2 * std_20)
        
        # Tính RSI thủ công
        delta = df['close'].diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=14).mean()
        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))
        rsi_value = rsi.iloc[-1]
        
        # Quyết định vùng giá đơn giản
        if current_price < bb_lower and rsi_value < 30:
            zone_type = "STRONG_BUY"
            confidence = 75
        elif current_price < sma_20 and rsi_value < 50:
            zone_type = "BUY"
            confidence = 60
        elif current_price > bb_upper and rsi_value > 70:
            zone_type = "STRONG_SELL"
            confidence = 75
        elif current_price > sma_20 and rsi_value > 50:
            zone_type = "SELL"
            confidence = 60
        else:
            zone_type = "HOLD"
            confidence = 50
        
        # Generate trading advice for fallback
        trading_advice = {
            "action": zone_type,
            "entry_price": f"{bb_lower:.2f} - {sma_20:.2f}" if zone_type in ["BUY", "STRONG_BUY"] else "Chờ điều chỉnh",
            "stop_loss": f"{bb_lower * 0.96:.2f}",
            "take_profit": f"{bb_upper:.2f}",
            "risk_level": "Trung bình",
            "rationale": f"Phân tích cơ bản: Giá {current_price:.2f}, SMA {sma_20:.2f}, RSI {rsi_value:.0f}",
            "caution": "Phân tích đơn giản - nên xem xét thêm các yếu tố khác."
        }
        
        return {
            "current_price": float(current_price),
            "zones": [{
                "type": zone_type,
                "price_range": {
                    "min": float(bb_lower),
                    "max": float(bb_upper)
                },
                "confidence": confidence,
                "indicators": ["SMA", f"RSI {rsi_value:.1f}"],
                "description": f"Vùng {zone_type} (phân tích cơ bản)"
            }],
            "technical_levels": {
                "bollinger_upper": float(bb_upper),
                "bollinger_middle": float(sma_20),
                "bollinger_lower": float(bb_lower),
                "rsi": float(rsi_value)
            },
            "recommendation": zone_type,
            "trading_advice": trading_advice
        }


# Singleton instance
price_zones_engine = PriceZonesEngine()
