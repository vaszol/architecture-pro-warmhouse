package ru.warmhouse

import io.ktor.serialization.kotlinx.json.*
import io.ktor.server.application.*
import io.ktor.server.engine.*
import io.ktor.server.netty.*
import io.ktor.server.plugins.contentnegotiation.*
import io.ktor.server.response.*
import io.ktor.server.routing.*
import kotlinx.serialization.Serializable
import java.time.Instant
import kotlin.random.Random

@Serializable
data class Sensor(
    val id: String,
    val location: String,
    val value: Double,
    val unit: String = "Celsius",
    val status: String,
    val timestamp: String,
    val description: String
)

fun main() {
    embeddedServer(Netty, port = 8081, host = "0.0.0.0", module = Application::module)
        .start(wait = true)
}

fun Application.module() {
    install(ContentNegotiation) {
        json()
    }

    routing {
        get("/temperature") {
            val location = call.request.queryParameters["location"] ?: ""

            if (location.isBlank()) {
                call.respond(
                    mapOf("error" to "Location parameter is required")
                )
                return@get
            }
            val sensorId = when (location) {
                "Living Room" -> "1"
                "Bedroom" -> "2"
                "Kitchen" -> "3"
                else -> null
            }
            if (sensorId == null) {
                call.respond(
                    mapOf("error" to "Sensor with location '$location' not found")
                )
                return@get
            }

            val response = Sensor(
                id = sensorId, location = location, value = generateRandomTemperature(), unit = "Celsius",
                status = "OK", timestamp = Instant.now().toString(), description = ""
            )

            call.respond(response)
        }

        get("/temperature/{id}") {
            val sensorId = call.parameters["id"] ?: ""

            if (sensorId.isBlank()) {
                call.respond(
                    mapOf("error" to "Sensor ID is required")
                )
                return@get
            }

            val location = when (sensorId) {
                "1" -> "Living Room"
                "2" -> "Bedroom"
                "3" -> "Kitchen"
                else -> null
            }
            if (location == null) {
                call.respond(
                    mapOf("error" to "Sensor with ID '$sensorId' not found")
                )
                return@get
            }

            val response = Sensor(
                id = sensorId, location = location, value = generateRandomTemperature(), unit = "Celsius",
                status = "OK", timestamp = Instant.now().toString(), description = ""
            )

            call.respond(response)
        }

        get("/health") {
            call.respond(mapOf("status" to "OK"))
        }
    }
}

fun generateRandomTemperature(): Double {
    return Random.nextDouble(15.0, 30.0)
}