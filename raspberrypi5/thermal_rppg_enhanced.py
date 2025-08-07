import numpy as np
import cv2
import torch
import torch.nn as nn
import torch.nn.functional as F
from scipy import signal
from scipy.linalg import inv
from scipy.interpolate import UnivariateSpline
from scipy.stats import pearsonr
from collections import deque
import time
import threading
from dataclasses import dataclass
from typing import Optional, List, Tuple, Dict
import logging
from enum import Enum
import warnings
warnings.filterwarnings('ignore')

# MLX90640 imports
try:
    import board
    import busio
    import adafruit_mlx90640
    MLX90640_AVAILABLE = True
except ImportError:
    MLX90640_AVAILABLE = False
    logging.warning("MLX90640 libraries not available. Install with: pip install adafruit-circuitpython-mlx90640")

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class ProcessingMode(Enum):
    REAL_TIME = "real_time"
    HIGH_ACCURACY = "high_accuracy"
    PRIVACY_FOCUSED = "privacy_focused"

@dataclass
class ThermalrPPGConfig:
    """Configuration for thermal rPPG system"""
    sampling_rate: float = 30.0
    min_measurement_duration: int = 15
    max_measurement_duration: int = 300
    target_hr_range: Tuple[float, float] = (0.7, 4.0)  # Hz (42-240 BPM)
    privacy_level: str = "high"
    processing_mode: ProcessingMode = ProcessingMode.HIGH_ACCURACY
    use_deep_learning: bool = True
    enable_adaptive_filtering: bool = True
    roi_fusion_enabled: bool = True
    # Enhanced accuracy parameters
    use_ensemble_methods: bool = True
    use_advanced_detrending: bool = True
    use_multi_scale_analysis: bool = True
    use_phase_synchronization: bool = True
    enable_motion_compensation: bool = True

class AdvancedThermalDenoiser(nn.Module):
    """Enhanced deep learning based thermal signal denoiser with attention mechanism"""
    
    def __init__(self, input_length=512):
        super(AdvancedThermalDenoiser, self).__init__()
        
        # Multi-scale 1D CNN with dilated convolutions
        self.conv_scales = nn.ModuleList([
            # Scale 1: Fine details
            nn.Sequential(
                nn.Conv1d(1, 32, kernel_size=3, padding=1),
                nn.BatchNorm1d(32),
                nn.ReLU(),
                nn.Conv1d(32, 32, kernel_size=3, padding=1),
                nn.BatchNorm1d(32),
                nn.ReLU()
            ),
            # Scale 2: Medium features
            nn.Sequential(
                nn.Conv1d(1, 32, kernel_size=7, padding=3, dilation=2),
                nn.BatchNorm1d(32),
                nn.ReLU(),
                nn.Conv1d(32, 32, kernel_size=7, padding=3, dilation=2),
                nn.BatchNorm1d(32),
                nn.ReLU()
            ),
            # Scale 3: Coarse features
            nn.Sequential(
                nn.Conv1d(1, 32, kernel_size=15, padding=7, dilation=4),
                nn.BatchNorm1d(32),
                nn.ReLU(),
                nn.Conv1d(32, 32, kernel_size=15, padding=7, dilation=4),
                nn.BatchNorm1d(32),
                nn.ReLU()
            )
        ])
        
        # Attention mechanism
        self.attention = nn.Sequential(
            nn.Conv1d(96, 48, kernel_size=1),
            nn.ReLU(),
            nn.Conv1d(48, 3, kernel_size=1),
            nn.Softmax(dim=1)
        )
        
        # Final processing
        self.final_conv = nn.Sequential(
            nn.Conv1d(96, 64, kernel_size=5, padding=2),
            nn.BatchNorm1d(64),
            nn.ReLU(),
            nn.Dropout(0.2),
            nn.Conv1d(64, 32, kernel_size=5, padding=2),
            nn.BatchNorm1d(32),
            nn.ReLU(),
            nn.Conv1d(32, 1, kernel_size=3, padding=1)
        )
        
    def forward(self, x):
        # Multi-scale feature extraction
        features = []
        for scale_conv in self.conv_scales:
            features.append(scale_conv(x))
        
        # Concatenate multi-scale features
        multi_scale_features = torch.cat(features, dim=1)
        
        # Apply attention
        attention_weights = self.attention(multi_scale_features)
        weighted_features = []
        for i, feature in enumerate(features):
            weighted_features.append(feature * attention_weights[:, i:i+1, :])
        
        # Combine weighted features
        combined_features = torch.cat(weighted_features, dim=1)
        
        # Final processing with residual connection
        output = self.final_conv(combined_features)
        return output + x

class ImprovedVAE(nn.Module):
    """Enhanced VAE with LSTM for temporal modeling"""
    
    def __init__(self, input_dim=512, latent_dim=32, hidden_dim=128):
        super(ImprovedVAE, self).__init__()
        
        # Encoder with LSTM
        self.encoder_lstm = nn.LSTM(1, hidden_dim, num_layers=2, 
                                   batch_first=True, bidirectional=True)
        self.encoder_fc = nn.Sequential(
            nn.Linear(hidden_dim * 2, 128),
            nn.ReLU(),
            nn.Dropout(0.2),
            nn.Linear(128, 64),
            nn.ReLU()
        )
        
        self.fc_mu = nn.Linear(64, latent_dim)
        self.fc_logvar = nn.Linear(64, latent_dim)
        
        # Decoder with LSTM
        self.decoder_fc = nn.Sequential(
            nn.Linear(latent_dim, 64),
            nn.ReLU(),
            nn.Linear(64, 128),
            nn.ReLU(),
            nn.Linear(128, hidden_dim)
        )
        self.decoder_lstm = nn.LSTM(hidden_dim, 1, num_layers=2, 
                                   batch_first=True)
        
    def encode(self, x):
        # Reshape for LSTM: (batch, seq_len, features)
        x = x.transpose(1, 2)
        lstm_out, _ = self.encoder_lstm(x)
        # Take the last output
        h = self.encoder_fc(lstm_out[:, -1, :])
        return self.fc_mu(h), self.fc_logvar(h)
    
    def reparameterize(self, mu, logvar):
        std = torch.exp(0.5 * logvar)
        eps = torch.randn_like(std)
        return mu + eps * std
    
    def decode(self, z):
        h = self.decoder_fc(z)
        # Expand for LSTM
        h = h.unsqueeze(1).repeat(1, 512, 1)
        output, _ = self.decoder_lstm(h)
        return output.transpose(1, 2)
    
    def forward(self, x):
        mu, logvar = self.encode(x)
        z = self.reparameterize(mu, logvar)
        return self.decode(z), mu, logvar

class AdvancedKalmanFilter:
    """Enhanced Extended Kalman Filter with adaptive noise estimation"""
    
    def __init__(self, initial_hr=70.0):
        # State: [heart_rate, heart_rate_change, signal_phase, breathing_rate]
        self.state = np.array([initial_hr, 0.0, 0.0, 15.0], dtype=np.float64)
        self.P = np.eye(4, dtype=np.float64) * 10.0
        self.Q = np.diag([0.1, 0.01, 0.1, 0.05])  # Process noise
        self.R_base = np.array([[1.0]], dtype=np.float64)  # Base measurement noise
        self.dt = 1.0 / 30.0
        
        # Adaptive parameters
        self.innovation_history = deque(maxlen=30)
        self.measurement_history = deque(maxlen=100)
        
    def predict(self):
        """Enhanced prediction with physiological constraints"""
        # State transition with coupling between HR and breathing
        F = np.array([
            [1.0, self.dt, 0.0, 0.001],  # HR influenced by breathing
            [0.0, 0.98, 0.0, 0.0],       # HR change decay
            [0.0, 0.0, 1.0, 0.0],        # Phase evolution
            [0.0, 0.0, 0.0, 0.99]        # Breathing rate stability
        ], dtype=np.float64)
        
        self.state = F @ self.state
        
        # Apply physiological constraints
        self.state[0] = np.clip(self.state[0], 40.0, 200.0)  # HR
        self.state[3] = np.clip(self.state[3], 8.0, 30.0)    # Breathing
        
        # Adaptive process noise based on state uncertainty
        Q_adaptive = self.Q * (1.0 + 0.1 * np.trace(self.P))
        self.P = F @ self.P @ F.T + Q_adaptive
    
    def update(self, measurement, signal_quality, breathing_estimate=None):
        """Enhanced update with adaptive measurement noise"""
        H = np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float64)
        
        # Adaptive measurement noise based on signal quality and innovation
        R_adaptive = self.R_base * (2.0 / max(signal_quality, 0.1))
        
        # Innovation
        y = measurement - H @ self.state
        self.innovation_history.append(y[0])
        
        # Adapt R based on innovation statistics
        if len(self.innovation_history) >= 10:
            innovation_var = np.var(self.innovation_history)
            R_adaptive = R_adaptive * (1.0 + 0.5 * innovation_var / 100.0)
        
        S = H @ self.P @ H.T + R_adaptive
        K = self.P @ H.T @ inv(S)
        
        self.state = self.state + K @ y
        self.P = (np.eye(4) - K @ H) @ self.P
        
        # Update breathing rate if available
        if breathing_estimate is not None:
            self.state[3] = 0.7 * self.state[3] + 0.3 * breathing_estimate
        
        return self.state[0], self.state[3]

class EnhancedParticleFilter:
    """Enhanced Particle Filter with improved resampling and state representation"""
    
    def __init__(self, num_particles=200, initial_hr=70.0):
        self.num_particles = num_particles
        # Particles now include HR and phase
        self.particles = np.zeros((num_particles, 2))
        self.particles[:, 0] = np.random.normal(initial_hr, 10.0, num_particles)
        self.particles[:, 1] = np.random.uniform(0, 2*np.pi, num_particles)
        self.weights = np.ones(num_particles) / num_particles
        
        # Adaptive parameters
        self.process_noise_scale = 2.0
        self.measurement_noise_scale = 5.0
        
    def predict(self, dt=1/30.0):
        """Enhanced prediction with phase evolution"""
        # HR evolution
        hr_noise = np.random.normal(0, self.process_noise_scale, self.num_particles)
        self.particles[:, 0] += hr_noise
        self.particles[:, 0] = np.clip(self.particles[:, 0], 40.0, 200.0)
        
        # Phase evolution based on current HR
        phase_increment = 2 * np.pi * self.particles[:, 0] / 60.0 * dt
        self.particles[:, 1] = (self.particles[:, 1] + phase_increment) % (2 * np.pi)
    
    def update(self, measurement, signal_quality):
        """Enhanced update with quality-dependent weighting"""
        # Adaptive noise based on signal quality
        noise_std = self.measurement_noise_scale / max(signal_quality, 0.1)
        
        # Calculate likelihoods
        hr_diff = self.particles[:, 0] - measurement
        likelihoods = np.exp(-0.5 * (hr_diff / noise_std) ** 2)
        
        # Update weights
        self.weights *= likelihoods
        self.weights /= np.sum(self.weights)
        
        # Effective sample size
        eff_sample_size = 1.0 / np.sum(self.weights ** 2)
        if eff_sample_size < self.num_particles / 3:
            self._advanced_resample()
    
    def _advanced_resample(self):
        """Advanced resampling with diversity preservation"""
        # Stratified resampling
        positions = (np.arange(self.num_particles) + 
                    np.random.uniform(0, 1, self.num_particles)) / self.num_particles
        
        cumulative_sum = np.cumsum(self.weights)
        indices = np.searchsorted(cumulative_sum, positions)
        
        # Add small noise to maintain diversity
        self.particles = self.particles[indices]
        self.particles[:, 0] += np.random.normal(0, 0.5, self.num_particles)
        self.weights = np.ones(self.num_particles) / self.num_particles
    
    def get_estimate(self):
        """Get weighted estimates"""
        hr_estimate = np.average(self.particles[:, 0], weights=self.weights)
        phase_estimate = np.average(self.particles[:, 1], weights=self.weights)
        return hr_estimate, phase_estimate

class AdvancedSignalQualityEstimator:
    """Enhanced signal quality assessment with multiple metrics"""
    
    def __init__(self, sampling_rate=30.0):
        self.sampling_rate = sampling_rate
        self.target_band = (0.7, 4.0)
        self.quality_history = deque(maxlen=30)
        
    def comprehensive_quality_assessment(self, signal_segment, roi_name=None):
        """Comprehensive quality assessment with multiple advanced metrics"""
        if len(signal_segment) < 30:
            return {'overall': 0.1, 'snr': 0.1, 'spectral': 0.1, 
                   'temporal': 0.1, 'morphological': 0.1}
        
        # Basic metrics
        snr_score = self._enhanced_snr_score(signal_segment)
        spectral_score = self._enhanced_spectral_quality(signal_segment)
        temporal_score = self._temporal_consistency(signal_segment)
        morphological_score = self._morphological_quality(signal_segment)
        
        # Advanced metrics
        autocorr_score = self._autocorrelation_quality(signal_segment)
        entropy_score = self._entropy_quality(signal_segment)
        
        # ROI-specific weighting
        roi_weights = {
            'forehead': [0.3, 0.25, 0.15, 0.15, 0.1, 0.05],
            'left_cheek': [0.25, 0.25, 0.2, 0.15, 0.1, 0.05],
            'right_cheek': [0.25, 0.25, 0.2, 0.15, 0.1, 0.05],
            'nose_tip': [0.2, 0.3, 0.2, 0.15, 0.1, 0.05]
        }
        
        weights = roi_weights.get(roi_name, [0.25, 0.25, 0.15, 0.15, 0.1, 0.1])
        scores = [snr_score, spectral_score, temporal_score, 
                 morphological_score, autocorr_score, entropy_score]
        
        overall_quality = np.average(scores, weights=weights)
        overall_quality = np.clip(overall_quality, 0.0, 1.0)
        
        # Update history for temporal consistency
        self.quality_history.append(overall_quality)
        
        return {
            'overall': overall_quality,
            'snr': snr_score,
            'spectral': spectral_score,
            'temporal': temporal_score,
            'morphological': morphological_score,
            'autocorrelation': autocorr_score,
            'entropy': entropy_score
        }
    
    def _enhanced_snr_score(self, signal_segment):
        """Enhanced SNR calculation with wavelet denoising"""
        try:
            # Apply wavelet denoising first
            import pywt
            coeffs = pywt.wavedec(signal_segment, 'db4', level=4)
            # Soft thresholding
            threshold = 0.5 * np.std(signal_segment)
            coeffs_thresh = list(coeffs)
            coeffs_thresh[1:] = [pywt.threshold(c, threshold, 'soft') 
                                for c in coeffs_thresh[1:]]
            denoised = pywt.waverec(coeffs_thresh, 'db4')[:len(signal_segment)]
            
            # Bandpass filter
            sos = signal.butter(4, self.target_band, btype='band', 
                              fs=self.sampling_rate, output='sos')
            filtered_signal = signal.sosfilt(sos, denoised)
            
            signal_power = np.var(filtered_signal)
            noise_power = np.var(signal_segment - filtered_signal)
            
            if noise_power < 1e-10:
                return 1.0
            
            snr_db = 10 * np.log10(signal_power / noise_power)
            return np.clip(snr_db / 30.0, 0.0, 1.0)
        except:
            return 0.1
    
    def _enhanced_spectral_quality(self, signal_segment):
        """Enhanced spectral quality with peak prominence analysis"""
        try:
            # Apply window
            windowed = signal_segment * signal.windows.tukey(len(signal_segment), 0.1)
            
            # Compute power spectral density
            f, psd = signal.periodogram(windowed, self.sampling_rate)
            
            # Find peaks in HR band
            hr_mask = (f >= self.target_band[0]) & (f <= self.target_band[1])
            hr_psd = psd[hr_mask]
            hr_freqs = f[hr_mask]
            
            if len(hr_psd) == 0:
                return 0.1
            
            # Find peaks
            from scipy.signal import find_peaks
            peaks, properties = find_peaks(hr_psd, prominence=np.max(hr_psd)*0.3)
            
            if len(peaks) == 0:
                return 0.1
            
            # Calculate peak prominence ratio
            max_prominence = np.max(properties['prominences'])
            total_power = np.sum(psd)
            peak_power = np.sum(hr_psd[peaks])
            
            prominence_score = max_prominence / (np.mean(psd) + 1e-10)
            power_concentration = peak_power / (total_power + 1e-10)
            
            score = 0.6 * np.clip(prominence_score / 100, 0, 1) + \
                   0.4 * np.clip(power_concentration * 5, 0, 1)
            
            return score
        except:
            return 0.1
    
    def _temporal_consistency(self, signal_segment):
        """Temporal consistency with phase analysis"""
        try:
            # Hilbert transform for instantaneous phase
            analytic_signal = signal.hilbert(signal_segment)
            instantaneous_phase = np.unwrap(np.angle(analytic_signal))
            
            # Phase derivative (instantaneous frequency)
            inst_freq = np.diff(instantaneous_phase) * self.sampling_rate / (2 * np.pi)
            
            # Filter to HR range
            valid_freq = inst_freq[(inst_freq > 40) & (inst_freq < 200)]
            
            if len(valid_freq) < 10:
                return 0.1
            
            # Calculate consistency
            freq_std = np.std(valid_freq)
            freq_mean = np.mean(valid_freq)
            
            cv = freq_std / (freq_mean + 1e-10)
            consistency = 1.0 / (1.0 + cv)
            
            return np.clip(consistency, 0.0, 1.0)
        except:
            return 0.1
    
    def _morphological_quality(self, signal_segment):
        """Assess signal morphology quality"""
        try:
            # Normalize signal
            normalized = (signal_segment - np.mean(signal_segment)) / (np.std(signal_segment) + 1e-10)
            
            # Find peaks and troughs
            from scipy.signal import find_peaks
            peaks, _ = find_peaks(normalized, distance=int(self.sampling_rate * 0.5))
            troughs, _ = find_peaks(-normalized, distance=int(self.sampling_rate * 0.5))
            
            if len(peaks) < 2 or len(troughs) < 2:
                return 0.1
            
            # Calculate peak regularity
            peak_intervals = np.diff(peaks) / self.sampling_rate
            interval_cv = np.std(peak_intervals) / (np.mean(peak_intervals) + 1e-10)
            
            # Calculate amplitude consistency
            peak_amplitudes = normalized[peaks]
            amplitude_cv = np.std(peak_amplitudes) / (np.mean(peak_amplitudes) + 1e-10)
            
            regularity_score = 1.0 / (1.0 + interval_cv)
            amplitude_score = 1.0 / (1.0 + amplitude_cv)
            
            return np.clip(0.6 * regularity_score + 0.4 * amplitude_score, 0.0, 1.0)
        except:
            return 0.1
    
    def _autocorrelation_quality(self, signal_segment):
        """Autocorrelation-based quality metric"""
        try:
            # Compute autocorrelation
            autocorr = np.correlate(signal_segment, signal_segment, mode='full')
            autocorr = autocorr[len(autocorr)//2:]
            autocorr = autocorr / autocorr[0]
            
            # Find peaks in autocorrelation
            from scipy.signal import find_peaks
            min_distance = int(self.sampling_rate * 0.5)  # Min 0.5s between peaks
            peaks, properties = find_peaks(autocorr[min_distance:], 
                                         prominence=0.3, 
                                         distance=min_distance)
            
            if len(peaks) == 0:
                return 0.1
            
            # Quality based on first peak prominence
            first_peak_prominence = properties['prominences'][0] if len(properties['prominences']) > 0 else 0
            return np.clip(first_peak_prominence, 0.0, 1.0)
        except:
            return 0.1
    
    def _entropy_quality(self, signal_segment):
        """Shannon entropy-based quality metric"""
        try:
            # Compute spectral entropy
            f, psd = signal.periodogram(signal_segment, self.sampling_rate)
            
            # Normalize PSD
            psd_norm = psd / np.sum(psd)
            
            # Calculate entropy
            entropy = -np.sum(psd_norm * np.log2(psd_norm + 1e-10))
            max_entropy = np.log2(len(psd))
            
            # Lower entropy indicates more organized signal
            entropy_score = 1.0 - (entropy / max_entropy)
            
            return np.clip(entropy_score, 0.0, 1.0)
        except:
            return 0.1

class AdvancedSignalProcessor:
    """Advanced signal processing methods for improved accuracy"""
    
    def __init__(self, sampling_rate=30.0):
        self.sampling_rate = sampling_rate
        self.target_band = (0.7, 4.0)
        
    def advanced_detrending(self, signal):
        """Advanced detrending with multiple methods"""
        try:
            # Method 1: Polynomial detrending
            x = np.arange(len(signal))
            poly_order = min(5, len(signal) // 100)
            poly_coeffs = np.polyfit(x, signal, poly_order)
            poly_trend = np.polyval(poly_coeffs, x)
            detrended_poly = signal - poly_trend
            
            # Method 2: EMD-based detrending
            from PyEMD import EMD
            emd = EMD()
            try:
                IMFs = emd(signal)
                if len(IMFs) > 2:
                    # Remove low-frequency IMFs (trend)
                    detrended_emd = np.sum(IMFs[:-2], axis=0)
                else:
                    detrended_emd = detrended_poly
            except:
                detrended_emd = detrended_poly
            
            # Method 3: Wavelet-based detrending
            import pywt
            coeffs = pywt.wavedec(signal, 'db4', level=6)
            coeffs[0] = np.zeros_like(coeffs[0])  # Remove approximation (trend)
            detrended_wavelet = pywt.waverec(coeffs, 'db4')[:len(signal)]
            
            # Combine methods based on their effectiveness
            return 0.4 * detrended_poly + 0.3 * detrended_emd + 0.3 * detrended_wavelet
            
        except Exception as e:
            logger.warning(f"Advanced detrending failed: {e}")
            # Fallback to simple detrending
            return signal - np.mean(signal)
    
    def multi_scale_analysis(self, signal):
        """Multi-scale analysis for robust HR extraction"""
        try:
            scales = []
            
            # Scale 1: Original signal
            scales.append(self._analyze_scale(signal, "original"))
            
            # Scale 2: Downsampled by 2
            if len(signal) > 60:
                downsampled_2 = signal[::2]
                scales.append(self._analyze_scale(downsampled_2, "scale_2", 
                                                self.sampling_rate/2))
            
            # Scale 3: Smoothed signal
            from scipy.ndimage import gaussian_filter1d
            smoothed = gaussian_filter1d(signal, sigma=2)
            scales.append(self._analyze_scale(smoothed, "smoothed"))
            
            # Combine scale results
            return self._combine_scale_results(scales)
            
        except Exception as e:
            logger.warning(f"Multi-scale analysis failed: {e}")
            return None
    
    def _analyze_scale(self, signal, scale_name, fs=None):
        """Analyze signal at specific scale"""
        if fs is None:
            fs = self.sampling_rate
            
        try:
            # FFT analysis
            fft_result = np.fft.fft(signal * np.hanning(len(signal)))
            freqs = np.fft.fftfreq(len(signal), 1/fs)
            
            # Find peak in HR range
            hr_mask = (freqs > 0) & (freqs >= self.target_band[0]) & (freqs <= self.target_band[1])
            hr_fft = np.abs(fft_result[hr_mask])
            hr_freqs = freqs[hr_mask]
            
            if len(hr_fft) == 0:
                return None
            
            peak_idx = np.argmax(hr_fft)
            peak_freq = hr_freqs[peak_idx]
            peak_power = hr_fft[peak_idx]
            
            # Calculate confidence
            total_power = np.sum(hr_fft)
            confidence = peak_power / (total_power + 1e-10)
            
            return {
                'hr': peak_freq * 60,
                'confidence': confidence,
                'scale': scale_name
            }
        except:
            return None
    
    def _combine_scale_results(self, scales):
        """Intelligently combine results from multiple scales"""
        valid_scales = [s for s in scales if s is not None]
        
        if not valid_scales:
            return None
        
        # Weight by confidence
        hrs = [s['hr'] for s in valid_scales]
        confidences = [s['confidence'] for s in valid_scales]
        
        # Remove outliers
        median_hr = np.median(hrs)
        valid_idx = [i for i, hr in enumerate(hrs) 
                    if abs(hr - median_hr) < 20]
        
        if not valid_idx:
            return hrs[np.argmax(confidences)]
        
        valid_hrs = [hrs[i] for i in valid_idx]
        valid_conf = [confidences[i] for i in valid_idx]
        
        # Weighted average
        weights = np.array(valid_conf) / np.sum(valid_conf)
        return np.average(valid_hrs, weights=weights)
    
    def phase_synchronization_analysis(self, signals_dict):
        """Analyze phase synchronization between ROIs"""
        try:
            if len(signals_dict) < 2:
                return {}
            
            # Calculate instantaneous phases
            phases = {}
            for roi, signal in signals_dict.items():
                analytic = signal.hilbert(signal)
                phases[roi] = np.angle(analytic)
            
            # Calculate phase locking values
            plv_matrix = {}
            roi_names = list(phases.keys())
            
            for i in range(len(roi_names)):
                for j in range(i+1, len(roi_names)):
                    roi1, roi2 = roi_names[i], roi_names[j]
                    phase_diff = phases[roi1] - phases[roi2]
                    plv = np.abs(np.mean(np.exp(1j * phase_diff)))
                    plv_matrix[f"{roi1}_{roi2}"] = plv
            
            return plv_matrix
            
        except Exception as e:
            logger.warning(f"Phase synchronization analysis failed: {e}")
            return {}

class MLX90640Interface:
    """MLX90640 thermal sensor interface for Raspberry Pi 5"""
    
    def __init__(self, i2c_frequency=800000):
        """Initialize MLX90640 sensor
        
        Args:
            i2c_frequency: I2C bus frequency (default 800kHz for faster data transfer)
        """
        self.mlx = None
        self.frame_data = np.zeros((24, 32))  # MLX90640 resolution: 24x32
        self.is_initialized = False
        self.last_frame_time = 0
        self.frame_rate = 8.0  # MLX90640 max frame rate
        self.frame_interval = 1.0 / self.frame_rate
        
        if MLX90640_AVAILABLE:
            try:
                # Initialize I2C with higher frequency for better performance
                self.i2c = busio.I2C(board.SCL, board.SDA, frequency=i2c_frequency)
                self.mlx = adafruit_mlx90640.MLX90640(self.i2c)
                
                # Configure sensor settings
                self.mlx.refresh_rate = adafruit_mlx90640.RefreshRate.REFRESH_8_HZ
                
                # Wait for sensor to stabilize
                time.sleep(1.0)
                
                self.is_initialized = True
                logger.info("MLX90640 sensor initialized successfully")
                logger.info(f"Sensor serial number: {self.mlx.serial_number}")
                
            except Exception as e:
                logger.error(f"Failed to initialize MLX90640: {e}")
                self.is_initialized = False
        else:
            logger.warning("MLX90640 libraries not available - using simulation mode")
            self.is_initialized = False
    
    def read_frame(self):
        """Read thermal frame from MLX90640 sensor
        
        Returns:
            np.ndarray: 24x32 thermal image in Celsius, or None if failed
        """
        if not self.is_initialized or self.mlx is None:
            return self._simulate_thermal_frame()
        
        current_time = time.time()
        
        # Respect frame rate limit
        if current_time - self.last_frame_time < self.frame_interval:
            return None
        
        try:
            # Read raw thermal data
            self.mlx.getFrame(self.frame_data)
            self.last_frame_time = current_time
            
            # Convert to proper format and validate temperature range
            thermal_frame = np.array(self.frame_data, dtype=np.float32)
            
            # Validate temperature range (MLX90640: -40°C to 300°C)
            if np.any(thermal_frame < -50) or np.any(thermal_frame > 350):
                logger.warning("Invalid temperature readings detected")
                return None
            
            # Apply calibration if needed
            thermal_frame = self._apply_calibration(thermal_frame)
            
            return thermal_frame
            
        except Exception as e:
            logger.error(f"Failed to read MLX90640 frame: {e}")
            return None
    
    def _apply_calibration(self, thermal_frame):
        """Apply calibration corrections to thermal data"""
        # Basic noise filtering
        thermal_frame = cv2.GaussianBlur(thermal_frame, (3, 3), 0.5)
        
        # Temperature offset correction (if needed)
        # thermal_frame += calibration_offset
        
        return thermal_frame
    
    def _simulate_thermal_frame(self):
        """Simulate thermal frame when sensor not available"""
        # Generate realistic thermal data simulation
        base_temp = 25.0  # Room temperature
        face_temp = 35.0  # Typical face temperature
        
        # Create base frame
        frame = np.full((24, 32), base_temp, dtype=np.float32)
        
        # Add simulated face region (centered)
        face_y, face_x = 8, 12  # Center of 24x32 frame
        face_h, face_w = 8, 8   # Face size
        
        # Create face temperature pattern
        y_indices, x_indices = np.ogrid[0:face_h, 0:face_w]
        center_y, center_x = face_h // 2, face_w // 2
        
        # Gaussian temperature distribution for face
        distance = np.sqrt((y_indices - center_y)**2 + (x_indices - center_x)**2)
        face_pattern = face_temp * np.exp(-distance**2 / (2 * 2**2))
        
        # Apply face pattern to frame
        y_start = max(0, face_y - face_h // 2)
        y_end = min(24, face_y + face_h // 2)
        x_start = max(0, face_x - face_w // 2)
        x_end = min(32, face_x + face_w // 2)
        
        frame[y_start:y_end, x_start:x_end] = face_pattern[:y_end-y_start, :x_end-x_start]
        
        # Add realistic noise
        noise = np.random.normal(0, 0.5, frame.shape)
        frame += noise
        
        # Add subtle temporal variation (simulated heartbeat)
        heartbeat_freq = 1.2  # 72 BPM
        heartbeat_amplitude = 0.3  # ±0.3°C variation
        time_factor = np.sin(2 * np.pi * heartbeat_freq * time.time())
        frame[y_start:y_end, x_start:x_end] += heartbeat_amplitude * time_factor
        
        return frame
    
    def get_sensor_info(self):
        """Get sensor information and status"""
        if not self.is_initialized or self.mlx is None:
            return {
                'status': 'simulated',
                'model': 'MLX90640_SIMULATION',
                'resolution': '24x32',
                'frame_rate': f'{self.frame_rate}Hz'
            }
        
        try:
            return {
                'status': 'connected',
                'model': 'MLX90640',
                'serial_number': hex(self.mlx.serial_number),
                'resolution': '24x32',
                'frame_rate': f'{self.frame_rate}Hz',
                'refresh_rate': str(self.mlx.refresh_rate)
            }
        except:
            return {
                'status': 'error',
                'model': 'MLX90640',
                'resolution': '24x32'
            }
    
    def close(self):
        """Clean up sensor resources"""
        if self.mlx is not None:
            try:
                self.i2c.deinit()
                logger.info("MLX90640 sensor closed")
            except:
                pass
        self.is_initialized = False

class MotionCompensator:
    """Motion compensation for thermal imaging"""
    
    def __init__(self):
        self.reference_frame = None
        self.transform_history = deque(maxlen=10)
        
    def compensate_motion(self, thermal_frame, face_bbox):
        """Compensate for head motion"""
        try:
            if self.reference_frame is None:
                self.reference_frame = thermal_frame.copy()
                return thermal_frame, np.eye(3)
            
            # Extract face region
            x, y, w, h = face_bbox
            current_face = thermal_frame[y:y+h, x:x+w]
            ref_face = self.reference_frame[y:y+h, x:x+w]
            
            # Convert to uint8 for feature detection
            current_uint8 = cv2.normalize(current_face, None, 0, 255, 
                                        cv2.NORM_MINMAX).astype(np.uint8)
            ref_uint8 = cv2.normalize(ref_face, None, 0, 255, 
                                    cv2.NORM_MINMAX).astype(np.uint8)
            
            # Feature-based registration
            orb = cv2.ORB_create(nfeatures=500)
            kp1, des1 = orb.detectAndCompute(ref_uint8, None)
            kp2, des2 = orb.detectAndCompute(current_uint8, None)
            
            if des1 is None or des2 is None:
                return thermal_frame, np.eye(3)
            
            # Match features
            matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
            matches = matcher.match(des1, des2)
            
            if len(matches) < 10:
                return thermal_frame, np.eye(3)
            
            # Extract matched points
            src_pts = np.float32([kp1[m.queryIdx].pt for m in matches])
            dst_pts = np.float32([kp2[m.trainIdx].pt for m in matches])
            
            # Estimate transformation
            transform, mask = cv2.estimateAffinePartial2D(dst_pts, src_pts)
            
            if transform is None:
                return thermal_frame, np.eye(3)
            
            # Apply transformation
            compensated = cv2.warpAffine(thermal_frame, transform, 
                                       (thermal_frame.shape[1], thermal_frame.shape[0]))
            
            # Convert to full transformation matrix
            full_transform = np.eye(3)
            full_transform[:2, :] = transform
            
            self.transform_history.append(full_transform)
            
            return compensated, full_transform
            
        except Exception as e:
            logger.warning(f"Motion compensation failed: {e}")
            return thermal_frame, np.eye(3)
    
    def update_reference(self, thermal_frame, quality_score):
        """Update reference frame if quality is good"""
        if quality_score > 0.8:
            self.reference_frame = thermal_frame.copy()

class EnhancedThermalROIManager:
    """Enhanced ROI management with adaptive strategies"""
    
    def __init__(self):
        self.roi_configs = {
            'forehead': {'weight': 0.4, 'stability': 0.8, 'min_temp': 32.0},
            'left_cheek': {'weight': 0.25, 'stability': 0.6, 'min_temp': 31.0},
            'right_cheek': {'weight': 0.25, 'stability': 0.6, 'min_temp': 31.0},
            'nose_tip': {'weight': 0.1, 'stability': 0.4, 'min_temp': 30.0},
            'temple_left': {'weight': 0.15, 'stability': 0.7, 'min_temp': 32.0},
            'temple_right': {'weight': 0.15, 'stability': 0.7, 'min_temp': 32.0}
        }
        self.adaptive_weights = {roi: config['weight'] 
                               for roi, config in self.roi_configs.items()}
        self.roi_quality_history = {roi: deque(maxlen=30) for roi in self.roi_configs}
        
    def detect_face_thermal_enhanced(self, thermal_frame):
        """Enhanced face detection for thermal images"""
        try:
            # Temperature-based segmentation
            # Assuming thermal values represent temperature
            face_temp_range = (30.0, 38.0)  # Typical face temperature range
            
            # Normalize if needed
            if thermal_frame.max() <= 1.0:
                thermal_frame = thermal_frame * 40.0  # Assume 40°C max
            
            # Create mask for face temperature range
            face_mask = (thermal_frame >= face_temp_range[0]) & \
                       (thermal_frame <= face_temp_range[1])
            
            # Morphological operations to clean up mask
            kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
            face_mask = cv2.morphologyEx(face_mask.astype(np.uint8), 
                                       cv2.MORPH_CLOSE, kernel)
            face_mask = cv2.morphologyEx(face_mask, cv2.MORPH_OPEN, kernel)
            
            # Find largest connected component
            num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(
                face_mask, connectivity=8)
            
            if num_labels <= 1:  # No face found
                return None
            
            # Find largest component (excluding background)
            largest_idx = 1 + np.argmax(stats[1:, cv2.CC_STAT_AREA])
            x = stats[largest_idx, cv2.CC_STAT_LEFT]
            y = stats[largest_idx, cv2.CC_STAT_TOP]
            w = stats[largest_idx, cv2.CC_STAT_WIDTH]
            h = stats[largest_idx, cv2.CC_STAT_HEIGHT]
            
            # Validate face region
            aspect_ratio = w / h
            if aspect_ratio < 0.5 or aspect_ratio > 2.0:
                return None
            
            # Expand bbox slightly for better coverage
            expansion = 0.1
            x = max(0, int(x - w * expansion))
            y = max(0, int(y - h * expansion))
            w = min(thermal_frame.shape[1] - x, int(w * (1 + 2 * expansion)))
            h = min(thermal_frame.shape[0] - y, int(h * (1 + 2 * expansion)))
            
            return (x, y, w, h)
            
        except Exception as e:
            logger.warning(f"Enhanced face detection failed: {e}")
            return None
    
    def extract_enhanced_roi_signals(self, thermal_frame, face_bbox):
        """Extract signals with sub-pixel accuracy and temperature validation"""
        if face_bbox is None:
            return {}
        
        x, y, w, h = face_bbox
        roi_signals = {}
        
        try:
            # Enhanced ROI definitions with sub-regions
            rois = {
                'forehead': {
                    'bbox': (x + w//4, y, w//2, h//4),
                    'sub_regions': [(0.3, 0.3), (0.5, 0.3), (0.7, 0.3)]
                },
                'left_cheek': {
                    'bbox': (x, y + h//3, w//3, h//3),
                    'sub_regions': [(0.5, 0.5)]
                },
                'right_cheek': {
                    'bbox': (x + 2*w//3, y + h//3, w//3, h//3),
                    'sub_regions': [(0.5, 0.5)]
                },
                'nose_tip': {
                    'bbox': (x + 2*w//5, y + h//2, w//5, h//6),
                    'sub_regions': [(0.5, 0.8)]
                },
                'temple_left': {
                    'bbox': (x, y + h//6, w//4, h//4),
                    'sub_regions': [(0.7, 0.5)]
                },
                'temple_right': {
                    'bbox': (x + 3*w//4, y + h//6, w//4, h//4),
                    'sub_regions': [(0.3, 0.5)]
                }
            }
            
            for roi_name, roi_info in rois.items():
                rx, ry, rw, rh = roi_info['bbox']
                
                # Ensure ROI is within bounds
                rx = max(0, min(rx, thermal_frame.shape[1] - rw))
                ry = max(0, min(ry, thermal_frame.shape[0] - rh))
                rw = min(rw, thermal_frame.shape[1] - rx)
                rh = min(rh, thermal_frame.shape[0] - ry)
                
                if rw < 10 or rh < 10:
                    continue
                
                roi_region = thermal_frame[ry:ry+rh, rx:rx+rw]
                
                # Extract sub-region signals for better accuracy
                sub_signals = []
                for sub_x, sub_y in roi_info['sub_regions']:
                    sub_cx = int(rw * sub_x)
                    sub_cy = int(rh * sub_y)
                    
                    # Extract small patch around sub-region center
                    patch_size = 5
                    sx = max(0, sub_cx - patch_size//2)
                    sy = max(0, sub_cy - patch_size//2)
                    ex = min(rw, sub_cx + patch_size//2 + 1)
                    ey = min(rh, sub_cy + patch_size//2 + 1)
                    
                    if ex > sx and ey > sy:
                        patch = roi_region[sy:ey, sx:ex]
                        # Use Gaussian-weighted average for sub-pixel accuracy
                        weights = cv2.getGaussianKernel(patch.shape[0], 1.0) @ \
                                cv2.getGaussianKernel(patch.shape[1], 1.0).T
                        weighted_temp = np.sum(patch * weights) / np.sum(weights)
                        sub_signals.append(weighted_temp)
                
                if sub_signals:
                    # Combine sub-signals with outlier rejection
                    sub_signals = np.array(sub_signals)
                    median_temp = np.median(sub_signals)
                    mad = np.median(np.abs(sub_signals - median_temp))
                    valid_mask = np.abs(sub_signals - median_temp) < 3 * mad
                    
                    if np.any(valid_mask):
                        roi_signals[roi_name] = np.mean(sub_signals[valid_mask])
                    else:
                        roi_signals[roi_name] = median_temp
                        
        except Exception as e:
            logger.warning(f"Enhanced ROI extraction failed: {e}")
            
        return roi_signals
    
    def adaptive_weight_update(self, roi_qualities, roi_signals):
        """Enhanced adaptive weight update with temporal consistency"""
        if not roi_qualities:
            return
        
        # Update quality history
        for roi, quality in roi_qualities.items():
            if roi in self.roi_quality_history:
                self.roi_quality_history[roi].append(quality)
        
        # Calculate temporal consistency for each ROI
        temporal_scores = {}
        for roi, history in self.roi_quality_history.items():
            if len(history) >= 10:
                # Calculate variance in quality over time
                quality_variance = np.var(list(history))
                temporal_scores[roi] = 1.0 / (1.0 + quality_variance)
            else:
                temporal_scores[roi] = 0.5
        
        # Combine current quality with temporal consistency
        combined_scores = {}
        for roi in roi_qualities:
            current_quality = roi_qualities.get(roi, 0.5)
            temporal_score = temporal_scores.get(roi, 0.5)
            combined_scores[roi] = 0.7 * current_quality + 0.3 * temporal_score
        
        # Update weights using softmax with temperature
        temperature = 2.0  # Controls weight distribution sharpness
        scores_array = np.array(list(combined_scores.values()))
        exp_scores = np.exp(scores_array / temperature)
        weights = exp_scores / np.sum(exp_scores)
        
        # Apply momentum to weight updates
        momentum = 0.8
        for i, roi in enumerate(combined_scores.keys()):
            old_weight = self.adaptive_weights.get(roi, 0.2)
            new_weight = momentum * old_weight + (1 - momentum) * weights[i]
            self.adaptive_weights[roi] = new_weight

class EnhancedThermalrPPGSystem:
    """Enhanced Thermal rPPG System with improved accuracy"""
    
    def __init__(self, config: ThermalrPPGConfig = None):
        self.config = config or ThermalrPPGConfig()
        
        # Initialize MLX90640 sensor
        self.mlx_sensor = MLX90640Interface()
        
        # Initialize components
        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        self._initialize_enhanced_models()
        
        # Enhanced components
        self.roi_manager = EnhancedThermalROIManager()
        self.quality_estimator = AdvancedSignalQualityEstimator(self.config.sampling_rate)
        self.signal_processor = AdvancedSignalProcessor(self.config.sampling_rate)
        self.motion_compensator = MotionCompensator()
        self.privacy_processor = PrivacyPreservingProcessor(self.config.privacy_level)
        self.measurement_strategy = AdaptiveMeasurementStrategy(self.config)
        
        # Enhanced filters
        self.kalman_filter = AdvancedKalmanFilter()
        self.particle_filter = EnhancedParticleFilter()
        
        # Signal buffers with enhanced storage
        self.signal_buffer = {}
        self.quality_buffer = deque(maxlen=150)
        self.hr_history = deque(maxlen=100)
        self.confidence_history = deque(maxlen=100)
        
        # Ensemble components
        self.ensemble_predictions = deque(maxlen=10)
        
        # State
        self.is_measuring = False
        self.current_measurement_start = None
        self.frame_count = 0
        
        # Display sensor information
        sensor_info = self.mlx_sensor.get_sensor_info()
        logger.info(f"MLX90640 Status: {sensor_info['status']}")
        logger.info(f"Sensor Model: {sensor_info['model']}")
        logger.info(f"Resolution: {sensor_info['resolution']}")
        logger.info(f"Frame Rate: {sensor_info['frame_rate']}")
        
        logger.info("Enhanced Thermal rPPG System initialized successfully")
    
    def _initialize_enhanced_models(self):
        """Initialize enhanced deep learning models"""
        if not self.config.use_deep_learning:
            self.denoiser = None
            self.vae = None
            return
        
        try:
            self.denoiser = AdvancedThermalDenoiser().to(self.device)
            self.vae = ImprovedVAE().to(self.device)
            
            # Load pre-trained weights if available
            # self._load_pretrained_weights()
            
            # Set to evaluation mode
            self.denoiser.eval()
            self.vae.eval()
            
            logger.info("Enhanced deep learning models loaded successfully")
        except Exception as e:
            logger.warning(f"Could not load enhanced models: {e}")
            self.denoiser = None
            self.vae = None
    
    def process_frame_enhanced(self, thermal_frame):
        """Enhanced frame processing with all improvements"""
        self.frame_count += 1
        
        try:
            # Apply privacy protection
            if self.config.privacy_level != "none":
                thermal_frame = self.privacy_processor.apply_privacy_protection(thermal_frame)
            
            # Enhanced face detection
            face_bbox = self.roi_manager.detect_face_thermal_enhanced(thermal_frame)
            if face_bbox is None:
                return {'status': 'no_face_detected', 'heart_rate': None, 'quality': 0.0}
            
            # Motion compensation
            if self.config.enable_motion_compensation:
                thermal_frame, transform = self.motion_compensator.compensate_motion(
                    thermal_frame, face_bbox)
            
            # Extract enhanced ROI signals
            roi_signals = self.roi_manager.extract_enhanced_roi_signals(thermal_frame, face_bbox)
            if not roi_signals:
                return {'status': 'roi_extraction_failed', 'heart_rate': None, 'quality': 0.0}
            
            # Update signal buffers
            self._update_signal_buffers(roi_signals)
            
            # Check if we have enough data
            min_samples = int(self.config.sampling_rate * 15)  # 15 seconds minimum
            if not self._has_sufficient_data(min_samples):
                return {'status': 'insufficient_data', 'heart_rate': None, 'quality': 0.0}
            
            # Enhanced signal processing
            processed_signals = self._process_signals_enhanced()
            
            # Extract heart rate with ensemble methods
            if self.config.use_ensemble_methods:
                heart_rate, confidence = self._ensemble_heart_rate_extraction(processed_signals)
            else:
                heart_rate, confidence = self._extract_heart_rate_enhanced(processed_signals)
            
            # Apply advanced filtering
            if heart_rate is not None:
                heart_rate = self._apply_advanced_filtering(heart_rate, confidence)
            
            # Update histories
            self.quality_buffer.append(confidence)
            self.hr_history.append(heart_rate)
            self.confidence_history.append(confidence)
            
            # Update motion compensator reference
            if confidence > 0.8:
                self.motion_compensator.update_reference(thermal_frame, confidence)
            
            return {
                'status': 'success',
                'heart_rate': heart_rate,
                'quality': confidence,
                'roi_count': len(roi_signals),
                'frame_count': self.frame_count,
                'processing_time': time.time() - self.current_measurement_start
            }
            
        except Exception as e:
            logger.error(f"Enhanced frame processing error: {e}")
            return {'status': 'processing_error', 'heart_rate': None, 'quality': 0.0}
    
    def _process_signals_enhanced(self):
        """Enhanced signal processing with all improvements"""
        processed_signals = {}
        
        for roi_name, roi_data in self.signal_buffer.items():
            if len(roi_data['values']) < 30:
                continue
            
            signal_array = np.array(roi_data['values'])
            
            # Advanced detrending
            if self.config.use_advanced_detrending:
                signal_processed = self.signal_processor.advanced_detrending(signal_array)
            else:
                signal_processed = self._preprocess_signal(signal_array)
            
            # Apply deep learning enhancement
            if self.denoiser is not None and len(signal_processed) >= 128:
                signal_processed = self._apply_enhanced_deep_learning(signal_processed)
            
            # Comprehensive quality assessment
            quality_metrics = self.quality_estimator.comprehensive_quality_assessment(
                signal_processed, roi_name)
            
            processed_signals[roi_name] = {
                'signal': signal_processed,
                'quality': quality_metrics['overall'],
                'quality_metrics': quality_metrics,
                'weight': self.roi_manager.adaptive_weights.get(roi_name, 0.2)
            }
        
        # Update adaptive weights based on quality
        roi_qualities = {roi: data['quality'] for roi, data in processed_signals.items()}
        roi_signals = {roi: data['signal'] for roi, data in processed_signals.items()}
        self.roi_manager.adaptive_weight_update(roi_qualities, roi_signals)
        
        return processed_signals
    
    def _apply_enhanced_deep_learning(self, signal):
        """Apply enhanced deep learning processing"""
        try:
            signal_length = len(signal)
            
            # Prepare for network
            if signal_length > 512:
                # Use sliding window for long signals
                window_size = 512
                stride = 256
                enhanced_windows = []
                
                for i in range(0, signal_length - window_size + 1, stride):
                    window = signal[i:i + window_size]
                    enhanced_window = self._process_window_with_dl(window)
                    enhanced_windows.append(enhanced_window)
                
                # Combine windows with overlap averaging
                enhanced_signal = self._combine_windows(enhanced_windows, 
                                                      signal_length, stride)
            else:
                # Pad if necessary
                if signal_length < 512:
                    padded_signal = np.pad(signal, (0, 512 - signal_length), 
                                         mode='reflect')
                else:
                    padded_signal = signal
                
                enhanced_signal = self._process_window_with_dl(padded_signal)
                enhanced_signal = enhanced_signal[:signal_length]
            
            return enhanced_signal
            
        except Exception as e:
            logger.warning(f"Enhanced deep learning processing failed: {e}")
            return signal
    
    def _process_window_with_dl(self, window):
        """Process single window with deep learning models"""
        # Normalize
        window_norm = (window - np.mean(window)) / (np.std(window) + 1e-8)
        
        # Convert to tensor
        window_tensor = torch.FloatTensor(window_norm).unsqueeze(0).unsqueeze(0)
        window_tensor = window_tensor.to(self.device)
        
        with torch.no_grad():
            # Apply denoiser
            denoised = self.denoiser(window_tensor)
            
            # Apply VAE for additional enhancement
            if self.vae is not None:
                reconstructed, _, _ = self.vae(denoised)
                enhanced = 0.7 * denoised + 0.3 * reconstructed
            else:
                enhanced = denoised
        
        # Convert back
        enhanced_np = enhanced.cpu().numpy().squeeze()
        
        # Denormalize
        return enhanced_np * np.std(window) + np.mean(window)
    
    def _ensemble_heart_rate_extraction(self, processed_signals):
        """Ensemble method for heart rate extraction"""
        if not processed_signals:
            return None, 0.0
        
        ensemble_results = []
        
        # Method 1: FFT-based
        hr_fft, conf_fft = self._extract_heart_rate_enhanced(processed_signals)
        if hr_fft is not None:
            ensemble_results.append({'method': 'fft', 'hr': hr_fft, 
                                   'confidence': conf_fft})
        
        # Method 2: Autocorrelation-based
        hr_autocorr, conf_autocorr = self._autocorrelation_heart_rate(processed_signals)
        if hr_autocorr is not None:
            ensemble_results.append({'method': 'autocorr', 'hr': hr_autocorr, 
                                   'confidence': conf_autocorr})
        
        # Method 3: Peak detection-based
        hr_peaks, conf_peaks = self._peak_detection_heart_rate(processed_signals)
        if hr_peaks is not None:
            ensemble_results.append({'method': 'peaks', 'hr': hr_peaks, 
                                   'confidence': conf_peaks})
        
        # Method 4: Multi-scale analysis
        if self.config.use_multi_scale_analysis:
            for roi_name, roi_data in processed_signals.items():
                hr_multiscale = self.signal_processor.multi_scale_analysis(
                    roi_data['signal'])
                if hr_multiscale is not None:
                    ensemble_results.append({'method': f'multiscale_{roi_name}', 
                                           'hr': hr_multiscale, 
                                           'confidence': roi_data['quality']})
        
        if not ensemble_results:
            return None, 0.0
        
        # Combine ensemble results
        return self._combine_ensemble_results(ensemble_results)
    
    def _extract_heart_rate_enhanced(self, processed_signals):
        """Enhanced FFT-based heart rate extraction"""
        if not processed_signals:
            return None, 0.0
        
        heart_rates = []
        qualities = []
        weights = []
        
        for roi_name, roi_data in processed_signals.items():
            signal = roi_data['signal']
            quality = roi_data['quality']
            weight = roi_data['weight']
            
            if len(signal) < 60:  # Need at least 2 seconds
                continue
            
            # Enhanced FFT with zero-padding
            fft_length = 2 ** int(np.ceil(np.log2(len(signal) * 4)))  # 4x zero-padding
            
            # Apply advanced window
            window = signal.windows.tukey(len(signal), alpha=0.1)
            windowed_signal = signal * window
            
            # FFT with zero-padding
            fft_signal = np.fft.fft(windowed_signal, n=fft_length)
            freqs = np.fft.fftfreq(fft_length, 1/self.config.sampling_rate)
            
            # Focus on positive frequencies in HR range
            positive_mask = freqs > 0
            hr_mask = positive_mask & (freqs >= self.config.target_hr_range[0]) & \
                     (freqs <= self.config.target_hr_range[1])
            
            if not np.any(hr_mask):
                continue
            
            hr_freqs = freqs[hr_mask]
            hr_magnitudes = np.abs(fft_signal[hr_mask])
            
            # Find peaks with prominence
            from scipy.signal import find_peaks
            peaks, properties = find_peaks(hr_magnitudes, 
                                         prominence=np.max(hr_magnitudes) * 0.3)
            
            if len(peaks) > 0:
                # Select most prominent peak
                best_peak_idx = peaks[np.argmax(properties['prominences'])]
                peak_freq = hr_freqs[best_peak_idx]
                
                # Refine frequency estimate using parabolic interpolation
                if best_peak_idx > 0 and best_peak_idx < len(hr_magnitudes) - 1:
                    y1 = hr_magnitudes[best_peak_idx - 1]
                    y2 = hr_magnitudes[best_peak_idx]
                    y3 = hr_magnitudes[best_peak_idx + 1]
                    
                    delta = 0.5 * (y1 - y3) / (y1 - 2*y2 + y3 + 1e-10)
                    refined_idx = best_peak_idx + delta
                    
                    if 0 <= refined_idx < len(hr_freqs):
                        peak_freq = hr_freqs[int(refined_idx)] + \
                                   (refined_idx - int(refined_idx)) * \
                                   (hr_freqs[min(int(refined_idx) + 1, len(hr_freqs) - 1)] - 
                                    hr_freqs[int(refined_idx)])
                
                hr = peak_freq * 60.0
                
                if 40 <= hr <= 200:
                    heart_rates.append(hr)
                    qualities.append(quality)
                    weights.append(weight)
        
        if not heart_rates:
            return None, 0.0
        
        # Robust combination using Huber weights
        heart_rates = np.array(heart_rates)
        median_hr = np.median(heart_rates)
        
        # Calculate Huber weights
        residuals = np.abs(heart_rates - median_hr)
        threshold = 1.4826 * np.median(residuals)  # MAD-based threshold
        huber_weights = np.where(residuals <= threshold, 1.0, threshold / residuals)
        
        # Combine with quality and ROI weights
        combined_weights = huber_weights * np.array(qualities) * np.array(weights)
        combined_weights /= np.sum(combined_weights)
        
        final_hr = np.average(heart_rates, weights=combined_weights)
        final_confidence = np.average(qualities, weights=weights)
        
        return final_hr, final_confidence
    
    def _autocorrelation_heart_rate(self, processed_signals):
        """Autocorrelation-based heart rate extraction"""
        try:
            all_hrs = []
            all_confidences = []
            
            for roi_name, roi_data in processed_signals.items():
                signal = roi_data['signal']
                
                if len(signal) < 60:
                    continue
                
                # Compute autocorrelation
                autocorr = np.correlate(signal, signal, mode='full')
                autocorr = autocorr[len(autocorr)//2:]
                autocorr = autocorr / autocorr[0]
                
                # Find peaks
                min_lag = int(self.config.sampling_rate * 0.3)  # Min 200 BPM
                max_lag = int(self.config.sampling_rate * 1.5)  # Max 40 BPM
                
                search_region = autocorr[min_lag:max_lag]
                peaks, properties = signal.find_peaks(search_region, 
                                                    prominence=0.3,
                                                    distance=min_lag)
                
                if len(peaks) > 0:
                    # Find strongest peak
                    best_peak = peaks[np.argmax(properties['prominences'])]
                    lag = best_peak + min_lag
                    
                    hr = 60.0 * self.config.sampling_rate / lag
                    confidence = properties['prominences'][np.argmax(properties['prominences'])]
                    
                    all_hrs.append(hr)
                    all_confidences.append(confidence * roi_data['quality'])
            
            if all_hrs:
                weights = np.array(all_confidences) / np.sum(all_confidences)
                return np.average(all_hrs, weights=weights), np.mean(all_confidences)
            
            return None, 0.0
            
        except Exception as e:
            logger.warning(f"Autocorrelation HR extraction failed: {e}")
            return None, 0.0
    
    def _peak_detection_heart_rate(self, processed_signals):
        """Peak detection-based heart rate extraction"""
        try:
            all_hrs = []
            all_confidences = []
            
            for roi_name, roi_data in processed_signals.items():
                signal = roi_data['signal']
                
                if len(signal) < 60:
                    continue
                
                # Find peaks
                min_distance = int(self.config.sampling_rate * 0.3)  # Min 200 BPM
                peaks, properties = signal.find_peaks(signal, 
                                                    distance=min_distance,
                                                    prominence=np.std(signal) * 0.5)
                
                if len(peaks) >= 3:
                    # Calculate inter-beat intervals
                    intervals = np.diff(peaks) / self.config.sampling_rate
                    
                    # Remove outliers
                    median_interval = np.median(intervals)
                    mad = np.median(np.abs(intervals - median_interval))
                    valid_mask = np.abs(intervals - median_interval) < 3 * mad
                    
                    if np.sum(valid_mask) >= 2:
                        valid_intervals = intervals[valid_mask]
                        mean_interval = np.mean(valid_intervals)
                        hr = 60.0 / mean_interval
                        
                        # Confidence based on interval regularity
                        interval_cv = np.std(valid_intervals) / mean_interval
                        confidence = 1.0 / (1.0 + interval_cv) * roi_data['quality']
                        
                        all_hrs.append(hr)
                        all_confidences.append(confidence)
            
            if all_hrs:
                weights = np.array(all_confidences) / np.sum(all_confidences)
                return np.average(all_hrs, weights=weights), np.mean(all_confidences)
            
            return None, 0.0
            
        except Exception as e:
            logger.warning(f"Peak detection HR extraction failed: {e}")
            return None, 0.0
    
    def _combine_ensemble_results(self, ensemble_results):
        """Intelligently combine ensemble results"""
        if not ensemble_results:
            return None, 0.0
        
        # Group by method type
        method_groups = {}
        for result in ensemble_results:
            method_type = result['method'].split('_')[0]
            if method_type not in method_groups:
                method_groups[method_type] = []
            method_groups[method_type].append(result)
        
        # Calculate method consensus
        method_estimates = []
        for method_type, results in method_groups.items():
            hrs = [r['hr'] for r in results]
            confidences = [r['confidence'] for r in results]
            
            if len(hrs) == 1:
                method_estimates.append({
                    'method': method_type,
                    'hr': hrs[0],
                    'confidence': confidences[0],
                    'variance': 0
                })
            else:
                weights = np.array(confidences) / np.sum(confidences)
                mean_hr = np.average(hrs, weights=weights)
                variance = np.average((np.array(hrs) - mean_hr) ** 2, weights=weights)
                
                method_estimates.append({
                    'method': method_type,
                    'hr': mean_hr,
                    'confidence': np.mean(confidences),
                    'variance': variance
                })
        
        # Remove outlier methods
        hrs = [m['hr'] for m in method_estimates]
        median_hr = np.median(hrs)
        valid_methods = [m for m in method_estimates 
                        if abs(m['hr'] - median_hr) < 15]
        
        if not valid_methods:
            valid_methods = method_estimates
        
        # Final combination with uncertainty weighting
        total_weight = 0
        weighted_hr = 0
        
        for method in valid_methods:
            # Weight by confidence and inverse variance
            weight = method['confidence'] / (1 + method['variance'])
            weighted_hr += method['hr'] * weight
            total_weight += weight
        
        final_hr = weighted_hr / total_weight
        
        # Calculate final confidence
        hr_variance = np.var([m['hr'] for m in valid_methods])
        consistency_score = 1.0 / (1.0 + hr_variance / 100.0)
        avg_confidence = np.mean([m['confidence'] for m in valid_methods])
        
        final_confidence = 0.7 * avg_confidence + 0.3 * consistency_score
        
        # Store ensemble prediction
        self.ensemble_predictions.append({
            'hr': final_hr,
            'confidence': final_confidence,
            'methods': len(valid_methods),
            'timestamp': time.time()
        })
        
        return final_hr, final_confidence
    
    def _apply_advanced_filtering(self, heart_rate, confidence):
        """Apply advanced adaptive filtering"""
        try:
            # Update Kalman filter
            self.kalman_filter.predict()
            kalman_hr, breathing_rate = self.kalman_filter.update(heart_rate, confidence)
            
            # Update particle filter
            self.particle_filter.predict()
            self.particle_filter.update(heart_rate, confidence)
            particle_hr, phase = self.particle_filter.get_estimate()
            
            # Adaptive combination based on signal history
            if len(self.confidence_history) >= 10:
                recent_confidence = np.mean(list(self.confidence_history)[-10:])
                
                if recent_confidence > 0.8:
                    # High confidence: trust measurements more
                    alpha = 0.7
                    beta = 0.2
                    gamma = 0.1
                elif recent_confidence > 0.6:
                    # Medium confidence: balanced
                    alpha = 0.5
                    beta = 0.3
                    gamma = 0.2
                else:
                    # Low confidence: trust filters more
                    alpha = 0.3
                    beta = 0.4
                    gamma = 0.3
            else:
                # Default balanced weights
                alpha = 0.5
                beta = 0.3
                gamma = 0.2
            
            # Weighted combination
            filtered_hr = alpha * heart_rate + beta * kalman_hr + gamma * particle_hr
            
            # Apply physiological constraints
            if len(self.hr_history) >= 5:
                recent_hrs = [hr for hr in list(self.hr_history)[-5:] if hr is not None]
                if recent_hrs:
                    max_change = 10.0  # Max 10 BPM change per measurement
                    prev_hr = recent_hrs[-1]
                    if abs(filtered_hr - prev_hr) > max_change:
                        filtered_hr = prev_hr + np.sign(filtered_hr - prev_hr) * max_change
            
            return np.clip(filtered_hr, 40.0, 200.0)
            
        except Exception as e:
            logger.warning(f"Advanced filtering failed: {e}")
            return heart_rate
    
    def get_detailed_measurement_summary(self):
        """Get detailed summary with confidence intervals"""
        if not self.hr_history:
            return None
        
        recent_hrs = [hr for hr in list(self.hr_history)[-30:] if hr is not None]
        recent_qualities = list(self.quality_buffer)[-30:]
        
        if not recent_hrs:
            return None
        
        # Calculate statistics
        hr_array = np.array(recent_hrs)
        mean_hr = np.mean(hr_array)
        std_hr = np.std(hr_array)
        
        # Calculate confidence interval
        sem = std_hr / np.sqrt(len(hr_array))
        ci_95 = 1.96 * sem
        
        # Heart rate variability metrics
        if len(recent_hrs) >= 5:
            hr_diffs = np.diff(hr_array)
            rmssd = np.sqrt(np.mean(hr_diffs ** 2))
        else:
            rmssd = None
        
        # Ensemble statistics
        if self.ensemble_predictions:
            ensemble_data = list(self.ensemble_predictions)
            avg_methods = np.mean([e['methods'] for e in ensemble_data])
        else:
            avg_methods = 1
        
        return {
            'average_heart_rate': mean_hr,
            'heart_rate_std': std_hr,
            'heart_rate_ci_95': (mean_hr - ci_95, mean_hr + ci_95),
            'heart_rate_range': (np.min(hr_array), np.max(hr_array)),
            'average_quality': np.mean(recent_qualities) if recent_qualities else 0,
            'quality_std': np.std(recent_qualities) if recent_qualities else 0,
            'rmssd': rmssd,
            'measurement_count': len(recent_hrs),
            'total_frames': self.frame_count,
            'average_ensemble_methods': avg_methods,
            'measurement_duration': time.time() - self.current_measurement_start 
                                  if self.current_measurement_start else 0
        }
    
    # ... (나머지 기존 메서드들은 유지)
    
    def start_measurement(self):
        """Start measurement with MLX90640 sensor"""
        self.is_measuring = True
        self.current_measurement_start = time.time()
        self.frame_count = 0
        
        # Display sensor information
        sensor_info = self.mlx_sensor.get_sensor_info()
        logger.info("Starting enhanced thermal rPPG measurement...")
        logger.info(f"Using sensor: {sensor_info['model']} ({sensor_info['status']})")
        
        try:
            while self.is_measuring:
                # Read frame from MLX90640
                thermal_frame = self.mlx_sensor.read_frame()
                
                if thermal_frame is None:
                    time.sleep(0.01)  # Short sleep if no new frame
                    continue
                
                # Upscale thermal frame for better processing (24x32 -> 120x160)
                thermal_frame = cv2.resize(thermal_frame, (160, 120), 
                                         interpolation=cv2.INTER_CUBIC)
                
                # Enhanced processing
                result = self.process_frame_enhanced(thermal_frame)
                
                if result and result['heart_rate'] is not None:
                    self._display_enhanced_results(result)
                
                # Check completion
                elapsed_time = time.time() - self.current_measurement_start
                if self._should_complete_measurement(elapsed_time, result):
                    break
                    
        except KeyboardInterrupt:
            logger.info("Measurement interrupted by user")
        except Exception as e:
            logger.error(f"Measurement error: {e}")
        finally:
            self.stop_measurement()
    
    def _display_enhanced_results(self, result):
        """Display enhanced measurement results"""
        if result['heart_rate'] is not None:
            # Get recent statistics
            if len(self.hr_history) >= 5:
                recent_hrs = [hr for hr in list(self.hr_history)[-5:] if hr is not None]
                trend = "↑" if recent_hrs[-1] > recent_hrs[0] else "↓" if recent_hrs[-1] < recent_hrs[0] else "→"
            else:
                trend = ""
            
            print(f"\rHR: {result['heart_rate']:.1f} BPM {trend} | "
                  f"Quality: {result['quality']:.2f} | "
                  f"ROIs: {result['roi_count']} | "
                  f"Frame: {result['frame_count']} | "
                  f"Time: {result['processing_time']:.1f}s", end='', flush=True)
    
    def _convert_to_thermal(self, frame):
        """Convert frame to thermal format with MLX90640 considerations"""
        # MLX90640 outputs 32x24 resolution
        # This is a placeholder - in real implementation, this would interface
        # with actual MLX90640 library (e.g., Adafruit MLX90640)
        
        if len(frame.shape) == 3:
            thermal = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        else:
            thermal = frame
        
        # Simulate MLX90640 characteristics
        thermal = thermal.astype(np.float32)
        
        # MLX90640 temperature range simulation (typically -40°C to 300°C)
        # Convert to temperature values
        thermal = 20.0 + (thermal / 255.0) * 20.0  # Simulate 20-40°C range
        
        # Add typical MLX90640 noise characteristics
        noise = np.random.normal(0, 0.5, thermal.shape)  # ±0.5°C noise
        thermal = thermal + noise
        
        # Upsample from 32x24 to higher resolution if needed
        if thermal.shape[0] < 100:  # Assuming MLX90640 low resolution
            thermal = cv2.resize(thermal, (160, 120), interpolation=cv2.INTER_CUBIC)
        
        return thermal
    
    def stop_measurement(self):
        """Stop measurement with enhanced cleanup"""
        self.is_measuring = False
        
        # Close MLX90640 sensor
        self.mlx_sensor.close()
        
        # Save final summary
        summary = self.get_detailed_measurement_summary()
        if summary:
            logger.info(f"Measurement completed. Average HR: {summary['average_heart_rate']:.1f} ± {summary['heart_rate_std']:.1f} BPM")
        
        # Secure cleanup
        if self.config.privacy_level == "high":
            for roi_data in self.signal_buffer.values():
                self.privacy_processor.secure_delete(roi_data['values'])
                self.privacy_processor.secure_delete(roi_data['timestamps'])
        
        self.signal_buffer.clear()
        self.ensemble_predictions.clear()
        logger.info("Enhanced measurement stopped and data cleaned up")

# Example usage with enhanced configuration
def main():
    """Demonstration of the enhanced thermal rPPG system"""
    
    # Configure for maximum accuracy
    config = ThermalrPPGConfig(
        processing_mode=ProcessingMode.HIGH_ACCURACY,
        privacy_level="high",
        use_deep_learning=True,
        enable_adaptive_filtering=True,
        use_ensemble_methods=True,
        use_advanced_detrending=True,
        use_multi_scale_analysis=True,
        use_phase_synchronization=True,
        enable_motion_compensation=True,
        min_measurement_duration=30,
        max_measurement_duration=300,
        sampling_rate=8.0  # MLX90640 typical frame rate
    )
    
    # Initialize enhanced system
    thermal_rppg = EnhancedThermalrPPGSystem(config)
    
    print("=== Enhanced Thermal rPPG System ===")
    print(f"Privacy Level: {config.privacy_level}")
    print(f"Processing Mode: {config.processing_mode.value}")
    print(f"Ensemble Methods: {'Enabled' if config.use_ensemble_methods else 'Disabled'}")
    print(f"Motion Compensation: {'Enabled' if config.enable_motion_compensation else 'Disabled'}")
    print(f"Multi-scale Analysis: {'Enabled' if config.use_multi_scale_analysis else 'Disabled'}")
    print("\nOptimized for MLX90640 IR Array")
    print("\nPress Ctrl+C to stop measurement\n")
    
    try:
        # Start measurement with MLX90640
        thermal_rppg.start_measurement()
        
        # Get detailed summary
        summary = thermal_rppg.get_detailed_measurement_summary()
        if summary:
            print(f"\n\n=== Enhanced Measurement Summary ===")
            print(f"Average Heart Rate: {summary['average_heart_rate']:.1f} ± {summary['heart_rate_std']:.1f} BPM")
            print(f"95% Confidence Interval: {summary['heart_rate_ci_95'][0]:.1f} - {summary['heart_rate_ci_95'][1]:.1f} BPM")
            print(f"Heart Rate Range: {summary['heart_rate_range'][0]:.1f} - {summary['heart_rate_range'][1]:.1f} BPM")
            print(f"Average Quality: {summary['average_quality']:.3f} ± {summary['quality_std']:.3f}")
            if summary['rmssd'] is not None:
                print(f"RMSSD: {summary['rmssd']:.2f} BPM")
            print(f"Total Measurements: {summary['measurement_count']}")
            print(f"Total Frames Processed: {summary['total_frames']}")
            print(f"Average Ensemble Methods: {summary['average_ensemble_methods']:.1f}")
            print(f"Measurement Duration: {summary['measurement_duration']:.1f} seconds")
        
    except Exception as e:
        logger.error(f"System error: {e}")
    finally:
        thermal_rppg.stop_measurement()

if __name__ == "__main__":
    main()
