"""
Machine Learning Prediction Module
Train model từ dữ liệu lịch sử để dự đoán xu hướng giá
Sử dụng Random Forest + Feature Engineering từ Technical Indicators
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, Optional, Tuple
import warnings
warnings.filterwarnings('ignore')

try:
    from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
    from sklearn.preprocessing import StandardScaler
    from sklearn.model_selection import TimeSeriesSplit
    from sklearn.metrics import accuracy_score, classification_report
    SKLEARN_AVAILABLE = True
    print("✅ scikit-learn đã sẵn sàng cho ML Prediction")
except ImportError:
    SKLEARN_AVAILABLE = False
    print("⚠️ scikit-learn chưa cài đặt. Chạy: pip install scikit-learn")


class MLPredictor:
    """
    Machine Learning Predictor - Dự đoán xu hướng giá bằng ML
    
    Features:
    - Random Forest + Gradient Boosting ensemble
    - Feature engineering từ technical indicators
    - Time series cross-validation
    - Dự đoán xác suất MUA/BÁN/GIỮ
    """
    
    def __init__(self):
        self.models = {}  # Cache trained models per symbol
        self.scalers = {}
        self.feature_names = []
        self.min_training_days = 60  # Cần ít nhất 60 ngày để train
        
    def _create_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Feature Engineering - Tạo features từ dữ liệu giá/volume
        
        Returns:
            DataFrame với các features cho ML
        """
        features = pd.DataFrame(index=df.index)
        
        close = df['close'].values
        high = df['high'].values
        low = df['low'].values
        volume = df['volume'].values
        
        close_series = df['close']
        volume_series = df['volume']
        
        # === Price-based features ===
        # Returns (1, 3, 5, 10, 20 ngày)
        for period in [1, 3, 5, 10, 20]:
            features[f'return_{period}d'] = close_series.pct_change(period) * 100
        
        # Volatility (rolling std of returns)
        daily_returns = close_series.pct_change()
        for period in [5, 10, 20]:
            features[f'volatility_{period}d'] = daily_returns.rolling(period).std() * 100
        
        # === Moving Averages ===
        for period in [5, 10, 20, 50]:
            sma = close_series.rolling(period).mean()
            features[f'sma_{period}_ratio'] = (close_series / sma - 1) * 100
        
        # EMA
        for period in [12, 26]:
            ema = close_series.ewm(span=period, adjust=False).mean()
            features[f'ema_{period}_ratio'] = (close_series / ema - 1) * 100
        
        # === RSI ===
        delta = close_series.diff()
        gain = delta.clip(lower=0)
        loss = (-delta).clip(lower=0)
        avg_gain = gain.rolling(14).mean()
        avg_loss = loss.rolling(14).mean()
        rs = avg_gain / avg_loss.replace(0, np.nan)
        features['rsi_14'] = 100 - (100 / (1 + rs))
        
        # === MACD ===
        ema_12 = close_series.ewm(span=12, adjust=False).mean()
        ema_26 = close_series.ewm(span=26, adjust=False).mean()
        macd_line = ema_12 - ema_26
        signal_line = macd_line.ewm(span=9, adjust=False).mean()
        features['macd'] = macd_line
        features['macd_signal'] = signal_line
        features['macd_histogram'] = macd_line - signal_line
        
        # === Bollinger Bands ===
        sma_20 = close_series.rolling(20).mean()
        std_20 = close_series.rolling(20).std()
        upper_band = sma_20 + 2 * std_20
        lower_band = sma_20 - 2 * std_20
        bb_range = upper_band - lower_band
        features['bb_position'] = np.where(
            bb_range > 0,
            ((close_series - lower_band) / bb_range * 100),
            50
        )
        features['bb_width'] = (bb_range / sma_20) * 100
        
        # === Stochastic ===
        low_14 = df['low'].rolling(14).min()
        high_14 = df['high'].rolling(14).max()
        stoch_range = high_14 - low_14
        features['stoch_k'] = np.where(
            stoch_range > 0,
            ((close_series - low_14) / stoch_range * 100),
            50
        )
        features['stoch_d'] = features['stoch_k'].rolling(3).mean()
        
        # === Volume features ===
        avg_vol_20 = volume_series.rolling(20).mean()
        features['volume_ratio'] = volume_series / avg_vol_20.replace(0, np.nan)
        features['volume_change'] = volume_series.pct_change() * 100
        
        # OBV trend
        obv = (np.sign(close_series.diff()) * volume_series).cumsum()
        obv_sma = obv.rolling(20).mean()
        features['obv_trend'] = np.where(obv > obv_sma, 1, -1)
        
        # === Price patterns ===
        # Candlestick body size
        features['body_size'] = abs(df['close'] - df['open']) / df['open'] * 100
        # Upper shadow
        features['upper_shadow'] = (df['high'] - df[['close', 'open']].max(axis=1)) / df['open'] * 100
        # Lower shadow
        features['lower_shadow'] = (df[['close', 'open']].min(axis=1) - df['low']) / df['open'] * 100
        
        # === Trend strength ===
        # ADX approximation
        tr1 = df['high'] - df['low']
        tr2 = abs(df['high'] - close_series.shift(1))
        tr3 = abs(df['low'] - close_series.shift(1))
        tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        atr_14 = tr.rolling(14).mean()
        features['atr_ratio'] = (atr_14 / close_series) * 100
        
        # Price position in range
        high_20 = df['high'].rolling(20).max()
        low_20 = df['low'].rolling(20).min()
        range_20 = high_20 - low_20
        features['price_position_20d'] = np.where(
            range_20 > 0,
            ((close_series - low_20) / range_20 * 100),
            50
        )
        
        # === Day of week (seasonality) ===
        if 'time' in df.columns:
            try:
                dates = pd.to_datetime(df['time'])
                features['day_of_week'] = dates.dt.dayofweek
            except:
                features['day_of_week'] = 0
        else:
            features['day_of_week'] = 0
        
        return features
    
    def _create_labels(self, df: pd.DataFrame, forward_days: int = 5, 
                       buy_threshold: float = 2.0, sell_threshold: float = -2.0) -> pd.Series:
        """
        Tạo labels cho training:
        - 1 (MUA): Giá tăng > buy_threshold% trong forward_days ngày
        - -1 (BÁN): Giá giảm > sell_threshold% 
        - 0 (GIỮ): Giá dao động trong khoảng
        """
        future_return = df['close'].pct_change(forward_days).shift(-forward_days) * 100
        
        labels = pd.Series(0, index=df.index)  # Default: GIỮ
        labels[future_return > buy_threshold] = 1   # MUA
        labels[future_return < sell_threshold] = -1  # BÁN
        
        return labels
    
    def train(self, df: pd.DataFrame, symbol: str) -> Dict:
        """
        Train ML model cho một mã cổ phiếu
        
        Args:
            df: DataFrame với columns [time, open, high, low, close, volume]
            symbol: Mã cổ phiếu
            
        Returns:
            Dict với training metrics
        """
        if not SKLEARN_AVAILABLE:
            return {'error': 'scikit-learn chưa được cài đặt', 'accuracy': 0}
        
        if len(df) < self.min_training_days:
            return {'error': f'Cần ít nhất {self.min_training_days} ngày dữ liệu', 'accuracy': 0}
        
        try:
            # Create features & labels
            features = self._create_features(df)
            labels = self._create_labels(df)
            
            # Drop NaN rows
            valid_mask = features.notna().all(axis=1) & labels.notna()
            features = features[valid_mask]
            labels = labels[valid_mask]
            
            if len(features) < 50:
                return {'error': 'Không đủ dữ liệu sau khi xử lý', 'accuracy': 0}
            
            self.feature_names = features.columns.tolist()
            
            # Scale features
            scaler = StandardScaler()
            X = scaler.fit_transform(features)
            y = labels.values
            
            # Time Series Split (k=3 for limited data)
            n_splits = min(3, len(features) // 30)
            if n_splits < 2:
                n_splits = 2
            
            tscv = TimeSeriesSplit(n_splits=n_splits)
            
            # Train Random Forest
            rf = RandomForestClassifier(
                n_estimators=100,
                max_depth=8,
                min_samples_split=10,
                min_samples_leaf=5,
                random_state=42,
                class_weight='balanced',
                n_jobs=-1
            )
            
            # Train Gradient Boosting
            gb = GradientBoostingClassifier(
                n_estimators=80,
                max_depth=5,
                learning_rate=0.1,
                min_samples_split=10,
                random_state=42
            )
            
            # Cross-validation scores
            cv_scores = []
            for train_idx, test_idx in tscv.split(X):
                X_train, X_test = X[train_idx], X[test_idx]
                y_train, y_test = y[train_idx], y[test_idx]
                
                rf.fit(X_train, y_train)
                score = rf.score(X_test, y_test)
                cv_scores.append(score)
            
            # Final training on all data
            rf.fit(X, y)
            gb.fit(X, y)
            
            # Save models
            self.models[symbol] = {
                'rf': rf,
                'gb': gb,
                'trained_at': datetime.now(),
                'n_samples': len(X)
            }
            self.scalers[symbol] = scaler
            
            # Feature importance
            importances = rf.feature_importances_
            top_features = sorted(
                zip(self.feature_names, importances),
                key=lambda x: x[1], reverse=True
            )[:10]
            
            avg_cv_score = np.mean(cv_scores) * 100
            
            # Class distribution
            unique, counts = np.unique(y, return_counts=True)
            class_dist = dict(zip([int(u) for u in unique], [int(c) for c in counts]))
            
            print(f"✅ ML Model trained for {symbol}: accuracy={avg_cv_score:.1f}%, samples={len(X)}")
            
            return {
                'accuracy': round(avg_cv_score, 1),
                'n_samples': len(X),
                'cv_scores': [round(s * 100, 1) for s in cv_scores],
                'top_features': [(f, round(imp * 100, 1)) for f, imp in top_features[:5]],
                'class_distribution': class_dist,
                'trained_at': datetime.now().isoformat()
            }
            
        except Exception as e:
            print(f"❌ ML Training error for {symbol}: {e}")
            return {'error': str(e), 'accuracy': 0}
    
    def predict(self, df: pd.DataFrame, symbol: str) -> Optional[Dict]:
        """
        Dự đoán xu hướng cho symbol
        
        Args:
            df: DataFrame với dữ liệu gần nhất
            symbol: Mã cổ phiếu
            
        Returns:
            Dict với prediction results hoặc None
        """
        if not SKLEARN_AVAILABLE:
            return None
        
        # Auto-train nếu chưa có model
        if symbol not in self.models:
            train_result = self.train(df, symbol)
            if 'error' in train_result:
                return None
        
        # Check if model is stale (> 1 ngày)
        model_info = self.models.get(symbol)
        if model_info and (datetime.now() - model_info['trained_at']).total_seconds() > 86400:
            # Retrain
            self.train(df, symbol)
        
        try:
            features = self._create_features(df)
            
            # Get last row (latest data point)
            latest_features = features.iloc[-1:].copy()
            
            if latest_features.isna().any(axis=1).values[0]:
                # Fill NaN with column median
                for col in latest_features.columns:
                    if latest_features[col].isna().values[0]:
                        median_val = features[col].median()
                        latest_features[col] = median_val if not np.isnan(median_val) else 0
            
            scaler = self.scalers.get(symbol)
            if scaler is None:
                return None
            
            X = scaler.transform(latest_features)
            
            rf = self.models[symbol]['rf']
            gb = self.models[symbol]['gb']
            
            # Get predictions from both models
            rf_pred = rf.predict(X)[0]
            rf_proba = rf.predict_proba(X)[0]
            
            gb_pred = gb.predict(X)[0]
            gb_proba = gb.predict_proba(X)[0]
            
            # Ensemble: average probabilities
            # Align class labels
            rf_classes = list(rf.classes_)
            gb_classes = list(gb.classes_)
            
            ensemble_proba = {}
            for cls in [-1, 0, 1]:
                rf_p = rf_proba[rf_classes.index(cls)] if cls in rf_classes else 0
                gb_p = gb_proba[gb_classes.index(cls)] if cls in gb_classes else 0
                ensemble_proba[cls] = (rf_p * 0.5 + gb_p * 0.5)
            
            # Final prediction
            final_pred = max(ensemble_proba, key=ensemble_proba.get)
            
            signal_map = {1: "MUA", 0: "GIỮ", -1: "BÁN"}
            confidence = ensemble_proba[final_pred] * 100
            
            return {
                'ml_signal': signal_map.get(final_pred, "GIỮ"),
                'ml_confidence': round(confidence, 1),
                'probabilities': {
                    'buy': round(ensemble_proba.get(1, 0) * 100, 1),
                    'hold': round(ensemble_proba.get(0, 0) * 100, 1),
                    'sell': round(ensemble_proba.get(-1, 0) * 100, 1)
                },
                'model_accuracy': self.models[symbol].get('accuracy', 0) if symbol in self.models else 0,
                'n_training_samples': self.models[symbol].get('n_samples', 0) if symbol in self.models else 0
            }
            
        except Exception as e:
            print(f"❌ ML Prediction error for {symbol}: {e}")
            return None


# Singleton instance
ml_predictor = MLPredictor()
