import api from "./apiClient";

export async function uploadDocuments(files, onUploadProgress) {
  const formData = new FormData();
  Array.from(files).forEach((file) => formData.append("files", file));

  const { data } = await api.post("/documents/upload", formData, {
    headers: { "Content-Type": "multipart/form-data" },
    onUploadProgress,
  });
  return data;
}

export async function listDocuments() {
  const { data } = await api.get("/documents");
  return data;
}

export async function getDocument(documentId) {
  const { data } = await api.get(`/documents/${documentId}`);
  return data;
}

export async function deleteDocument(documentId) {
  await api.delete(`/documents/${documentId}`);
}
