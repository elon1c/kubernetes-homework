{{/* Common labels */}}
{{- define "hw.labels" -}}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version | quote }}
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
app.kubernetes.io/part-of: kubernetes-homework
{{- end -}}

{{/* Python image reference, shared by backend and load generator */}}
{{- define "hw.pythonImage" -}}
{{ printf "%s:%s" .Values.python.image.repository .Values.python.image.tag }}
{{- end -}}

{{/* Backend URL through the Service DNS name */}}
{{- define "hw.backendUrl" -}}
{{ printf "http://%s:%v" .Values.python.name .Values.python.service.port }}
{{- end -}}
