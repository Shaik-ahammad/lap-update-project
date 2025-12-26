import axios from "axios";

// ==============================================================================
// 1. CORE CONFIGURATION
// ==============================================================================
const API_URL = "http://localhost:8000"; 

export const api = axios.create({
  baseURL: API_URL,
  headers: {
    "Content-Type": "application/json",
  },
});

// Request Interceptor: Auto-attach JWT Token
api.interceptors.request.use((config) => {
  if (typeof window !== "undefined") {
    const token = localStorage.getItem("token");
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
  }
  return config;
}, (error) => {
  return Promise.reject(error);
});

// Response Interceptor: Handle 401 (Optional but recommended)
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      // Optional: Redirect to login or clear token
      // window.location.href = "/auth/login";
    }
    return Promise.reject(error);
  }
);

// ==============================================================================
// 2. AUTHENTICATION API
// ==============================================================================
export const AuthAPI = {
  login: async (email, password) => {
    // FastAPI OAuth2PasswordRequestForm requires form-data
    const formData = new FormData();
    formData.append("username", email); // Map email to username
    formData.append("password", password);
    
    return api.post("/auth/login", formData, {
      headers: { "Content-Type": "multipart/form-data" }
    });
  },
  
  register: async (userData) => {
    return api.post("/auth/register", userData);
  },

  getMe: async () => api.get("/auth/me")
};

// ==============================================================================
// 3. AI AGENT API
// ==============================================================================
export const AgentAPI = {
  // General Chat / Triage
  sendMessage: async (query: string, context: any = {}, role: string = "patient") => {
    const response = await api.post("/agent/execute", {
      user_query: query,
      role: role,
      context: context,
      agent_type: null // Let Router decide based on NLP
    });
    return response.data;
  },

  // Specific Action: Booking
  bookSlot: async (slotId: string, patientId: string) => {
    const response = await api.post("/agent/execute", {
      agent_type: "appointment",
      intent: "book",
      slot_id: slotId,
      patient_id: patientId,
      user_query: "Confirm booking" // Fallback query
    });
    return response.data;
  },

  // Specific Action: Doctor Query
  askDoctorAssistant: async (query: string) => {
    const response = await api.post("/agent/execute", {
      agent_type: "router", // Routes to Case/Inventory/Revenue based on query
      role: "doctor",
      user_query: query
    });
    return response.data;
  }
};

// ==============================================================================
// 4. DOCTOR DASHBOARD API (New)
// ==============================================================================
export const DoctorAPI = {
  getDashboardStats: async () => api.get("/doctor/dashboard"),
  
  getPatients: async () => api.get("/doctor/patients"),

  // The "Brain" Configuration
  updateConfig: async (config: {
    slot_duration: number;
    break_duration: number;
    work_start: string;
    work_end: string;
  }) => {
    return api.put("/doctor/config", config);
  },
  
  // Real-time Inventory Memory
  getInventoryMemory: async () => api.get("/agent/memory/inventory")
};

// ==============================================================================
// 5. DEFAULT EXPORT
// ==============================================================================
export default api;