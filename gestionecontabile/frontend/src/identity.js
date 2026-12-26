const STORAGE_KEY = 'casaspese_person_id'

export function getPersonId() {
  const value = localStorage.getItem(STORAGE_KEY) || ''
  // Se setPersonId e' mai stato chiamato con null/undefined (es. una risposta
  // API senza matchedPersonId), String(id) l'ha salvato come la stringa
  // letterale "undefined"/"null": truthy per il controllo `if (!personId)`
  // dei chiamanti, che quindi provano comunque a usarla come id valido
  // (es. GET api/persons/undefined -> 422, header X-Person-Id: undefined).
  return (value === 'undefined' || value === 'null') ? '' : value
}

export function setPersonId(id) {
  if (id == null) {
    clearPersonId()
    return
  }
  localStorage.setItem(STORAGE_KEY, String(id))
}

export function clearPersonId() {
  localStorage.removeItem(STORAGE_KEY)
}
